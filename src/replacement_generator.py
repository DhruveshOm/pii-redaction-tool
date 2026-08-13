"""
replacement_generator.py
========================
Generates realistic fake replacements for detected PII values using the
Faker library, and ensures CONSISTENCY: the same real value always receives
the same fake replacement throughout the entire document.

WHY CONSISTENCY MATTERS:
    If "Rashi Patil" appears 5 times in the document, all 5 occurrences must
    be replaced with the same fake name ("Emily Clarke"), not a different random
    name each time. Otherwise:

        Original : "Rashi Patil contacted Vikram Iyer. Later, Rashi Patil..."
        Bad      : "Emily Clarke contacted James Anderson. Later, Peter Parker..."  ← WRONG
        Good     : "Emily Clarke contacted James Anderson. Later, Emily Clarke..."  ← RIGHT

HOW WE ACHIEVE CONSISTENCY:
    A dictionary called `replacement_map` persists across all calls:
        replacement_map = {
            "Rashi Patil"         : "Emily Clarke",
            "rashi.patil@gmail.com" : "emily.clarke@example.com",
            ...
        }
    Before generating a new fake, we always check the map first.
    The key is normalised to lowercase for case-insensitive matching.

FAKER USAGE:
    Faker provides locale-aware fake data generators:
        fake.name()         → "Emily Clarke"
        fake.email()        → "emily.clarke@example.com"
        fake.phone_number() → formatted phone string
        fake.ipv4()         → "192.0.2.1"
    We use Faker(seed=42) for reproducibility across runs.

Author: Dhruvesh Singh Om
"""

from faker import Faker
from typing import Dict

# ─────────────────────────────────────────────────────────────────────────────
# Faker instance
# seed(42) makes Faker produce the same sequence of values every time
# the script is run — useful for reproducible test results.
# 'en_IN' locale gives Indian-style names and phone numbers.
# We fall back to the generic 'en_US' locale for types not well-covered
# by 'en_IN' (e.g. SSN, credit cards).
# ─────────────────────────────────────────────────────────────────────────────
_fake_en = Faker("en_US")   # for SSNs, credit cards, US-style data
_fake_in = Faker("en_IN")   # for Indian names, phones
Faker.seed(42)               # reproducible output


# ─────────────────────────────────────────────────────────────────────────────
# THE CONSISTENCY MAP
# This dictionary is the heart of the consistency guarantee.
# Key   : lowercase original PII value  (e.g. "rashi patil")
# Value : the fake replacement           (e.g. "Emily Clarke")
#
# We store the key in lowercase because the same name might appear as
# "Rashi Patil" and "RASHI PATIL" — both should get the same replacement.
# ─────────────────────────────────────────────────────────────────────────────
replacement_map: Dict[str, str] = {}


def _get_or_create(original: str, generator_fn) -> str:
    """
    Look up `original` in the replacement_map.
    If found, return the cached fake value.
    If not found, call generator_fn() to create a new fake, cache it, return it.

    Args:
        original     : the real PII value (e.g. "Rashi Patil")
        generator_fn : a zero-argument callable that produces a fake value

    Returns:
        str — the consistent fake replacement
    """
    key = original.strip().lower()   # normalise for case-insensitive lookup
    if key not in replacement_map:
        replacement_map[key] = generator_fn()
    return replacement_map[key]


# ─────────────────────────────────────────────────────────────────────────────
# PER-TYPE FAKE GENERATORS
# Each function below generates ONE fake value appropriate for its PII type.
# We wrap Faker calls in lambdas so they're lazy — only executed when needed.
# ─────────────────────────────────────────────────────────────────────────────

def fake_person() -> str:
    """Generate a realistic fake full name."""
    # fake.name() returns "Emily Clarke", "James Anderson", etc.
    return _fake_in.name()


def fake_email(original: str) -> str:
    """
    Generate a fake email that ends with @example.com (RFC 2606 reserved domain).
    Using @example.com makes it obvious the email is fake and prevents
    accidental delivery if someone tries to use the redacted document.
    """
    # We construct the email from a fake name to keep it realistic-looking
    name  = _fake_en.first_name().lower()
    sname = _fake_en.last_name().lower()
    return f"{name}.{sname}@example.com"


def fake_phone() -> str:
    """Generate a fake Indian mobile number in +91 XXXXXXXXXX format."""
    # Faker's phone_number() for en_IN gives Indian-formatted numbers
    # but formats vary. We produce a clean, consistent format ourselves.
    import random
    digits = "".join(str(random.randint(0, 9)) for _ in range(10))
    return f"+91 {digits}"


def fake_company() -> str:
    """Generate a fake company name."""
    return _fake_en.company()


def fake_address() -> str:
    """Generate a fake street address."""
    return _fake_en.address().replace("\n", ", ")


def fake_ssn() -> str:
    """Generate a fake SSN in the same ###-##-#### format."""
    return _fake_en.ssn()


def fake_credit_card() -> str:
    """Generate a fake credit card number that looks like the original format."""
    # We use a fixed-format fake to keep it clearly redacted
    cc = _fake_en.credit_card_number(card_type="visa")
    # Format as groups of 4 (Visa-style)
    return " ".join(cc[i:i+4] for i in range(0, min(len(cc), 16), 4))


def fake_dob() -> str:
    """Generate a clearly fake date (year 1900) so it's obviously not real."""
    # Using 1900 makes it obvious the date is synthetic
    import random
    day   = str(random.randint(1, 28)).zfill(2)
    month = str(random.randint(1, 12)).zfill(2)
    return f"{day}/{month}/1900"


def fake_ip() -> str:
    """
    Generate a fake IP in the 0.0.x.x range.
    0.0.0.0/8 is a non-routable range — clearly fake, will never route to
    a real server if accidentally used.
    """
    import random
    return f"0.0.{random.randint(0, 9)}.{random.randint(1, 9)}"


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────────────────────

def get_replacement(original: str, pii_type: str) -> str:
    """
    Return the fake replacement for a given real PII value and its type.

    This is the single public function called by redactor.py.
    It enforces the consistency guarantee via the replacement_map.

    Args:
        original : the real PII value (e.g. "Rashi Patil")
        pii_type : PII category (e.g. "PERSON", "EMAIL", "PHONE" …)

    Returns:
        str — a consistent fake replacement

    Supported pii_type values:
        PERSON, EMAIL, PHONE, COMPANY, LOCATION, ADDRESS,
        SSN, CREDIT_CARD, DOB, IP
    """
    # Dispatch table: maps pii_type → the appropriate generator function.
    # We use a dict of lambdas (deferred calls) rather than if/elif chains
    # for cleaner code and easy extensibility (add one line to add a new type).
    generators = {
        "PERSON"      : fake_person,
        "EMAIL"       : lambda: fake_email(original),
        "PHONE"       : fake_phone,
        "COMPANY"     : fake_company,
        "LOCATION"    : fake_address,
        "ADDRESS"     : fake_address,
        "SSN"         : fake_ssn,
        "CREDIT_CARD" : fake_credit_card,
        "DOB"         : fake_dob,
        "IP"          : fake_ip,
    }

    generator_fn = generators.get(pii_type)
    if generator_fn is None:
        # Unknown type — return a clearly-labelled placeholder
        return f"[REDACTED-{pii_type}]"

    return _get_or_create(original, generator_fn)


def get_map_snapshot() -> Dict[str, str]:
    """
    Return a copy of the current replacement_map.
    Useful for logging, debugging, or writing to a report.

    Returns:
        Dict[str, str] — { original_lower → fake_replacement }
    """
    return dict(replacement_map)
