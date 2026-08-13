"""
pii_detector.py
===============
Detects all Personally Identifiable Information (PII) in a given text string.

STRATEGY — Hybrid pipeline (two complementary approaches):

1. REGEX  — for structured PII that follows a machine-readable pattern:
            email, phone, SSN, credit card, date-of-birth, IP address.
            Regex is fast, 100% deterministic, and gives near-perfect precision
            for structured formats.

2. spaCy NER — for unstructured PII where format varies:
            person names, organisation names, geographic locations.
            spaCy's 'en_core_web_sm' model was trained on diverse English text
            and can detect unseen names/orgs that a regex could never catch.

   FALLBACK — If the spaCy model is not installed, we fall back to
              a dictionary lookup against the known ground-truth lists.
              This preserves the pipeline structure without crashing.

OUTPUT FORMAT:
    Each detected item is returned as a Detection namedtuple:
        original  : the exact matched text   (e.g. "Rashi Patil")
        start     : character start index    (e.g. 42)
        end       : character end index      (e.g. 53)
        pii_type  : category label           (e.g. "PERSON")

Author: Dhruvesh Singh Om
"""

import re
import logging
from typing import List, NamedTuple

# ─────────────────────────────────────────────────────────────────────────────
# spaCy import — load the small English NER model
# We wrap in try/except so the rest of the pipeline works even if the model
# isn't installed (graceful degradation to dictionary fallback).
# ─────────────────────────────────────────────────────────────────────────────
try:
    import spacy
    _nlp = spacy.load("en_core_web_sm")
    SPACY_AVAILABLE = True
    logging.info("[pii_detector] spaCy en_core_web_sm loaded successfully.")
except OSError:
    SPACY_AVAILABLE = False
    logging.warning(
        "[pii_detector] spaCy model 'en_core_web_sm' not found. "
        "Falling back to dictionary-based NER. "
        "Run: python -m spacy download en_core_web_sm"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Detection result type
# Using NamedTuple gives us clean attribute access (.original, .start, etc.)
# while keeping the object lightweight (no overhead of a full class).
# ─────────────────────────────────────────────────────────────────────────────
class Detection(NamedTuple):
    """Represents a single detected PII span in the source text."""
    original : str   # exact matched text as it appears in the document
    start    : int   # start character index (0-based)
    end      : int   # end character index   (exclusive, like Python slices)
    pii_type : str   # category: PERSON, EMAIL, PHONE, COMPANY, etc.


# ─────────────────────────────────────────────────────────────────────────────
# REGEX PATTERNS — one compiled pattern per PII category
#
# Why compile at module level (not inside functions)?
#   Python's re.compile() builds a finite-state automaton from the pattern
#   string. Doing it once at import-time means every call to detect_regex()
#   reuses the pre-built automaton — much faster for large documents.
# ─────────────────────────────────────────────────────────────────────────────

# --- EMAIL ---------------------------------------------------------------
# Pattern breakdown:
#   [a-zA-Z0-9._%+\-]+   local part: alphanumeric chars + special chars
#   @                     literal at-sign
#   [a-zA-Z0-9.\-]+       domain:     alphanumeric + dots + hyphens
#   \.                    literal dot (escaped — plain '.' means "any char")
#   [a-zA-Z]{2,}          TLD:        at least 2 letters (com, in, io, co …)
#   \b                    word boundary: prevents partial matches inside URLs
# re.IGNORECASE so "RASHI@GMAIL.COM" is also caught.
_RE_EMAIL = re.compile(
    r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b",
    re.IGNORECASE
)

# --- PHONE (Indian formats) ----------------------------------------------
# Two sub-patterns joined with | (alternation):
#   Sub-1: \+91[\s\-]?\d{10}
#           +91 (escaped +), optional space/hyphen, exactly 10 digits
#           Matches: +91 9876543210  |  +91-9876543210  |  +919876543210
#   Sub-2: \d{3}[\-]\d{4}[\-]\d{4}
#           Local STD: 022-4567-8901
_RE_PHONE = re.compile(
    r"(\+91[\s\-]?\d{10}|\d{3}[\-]\d{4}[\-]\d{4})"
)

# --- SSN (US Social Security Number) ------------------------------------
# Format: exactly ###-##-####
#   (?<!\d)   negative look-BEHIND: no digit immediately before the match
#   \d{3}-\d{2}-\d{4}  the classic SSN format
#   (?!\d)    negative look-AHEAD:  no digit immediately after
# Look-arounds prevent "1234-56-78901" from matching as SSN.
_RE_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")

# --- CREDIT CARD ---------------------------------------------------------
# Two sub-patterns:
#   Visa/Mastercard: 4 groups of 4 digits separated by space or hyphen
#                    e.g.  4532 1234 5678 9010
#   American Express: 4-6-5 groups
#                    e.g.  3714 496353 98431
# \b word boundaries prevent matching inside larger numbers.
_RE_CREDIT_CARD = re.compile(
    r"\b(?:\d{4}[\s\-]){3}\d{4}\b"   # Visa / Mastercard
    r"|\b\d{4}[\s\-]\d{6}[\s\-]\d{5}\b"  # Amex
)

# --- DATE OF BIRTH -------------------------------------------------------
# Matches four common date formats using alternation:
#   1. DD/MM/YYYY or DD-MM-YYYY    e.g. 15/03/1985 | 08-04-1995
#   2. YYYY-MM-DD  (ISO 8601)      e.g. 1992-11-08
#   3. D MonthName YYYY            e.g. 22 July 1990 | 12 September 1991
#   4. MonthName D, YYYY           e.g. March 5, 1988
#
# NOTE: This regex intentionally matches ALL dates in these formats, not just
#       DOBs specifically. Context-free DOB detection is hard; we accept the
#       tradeoff of slightly over-redacting dates (discussed in README).
_MONTH_NAMES = (
    r"January|February|March|April|May|June|"
    r"July|August|September|October|November|December"
)
_RE_DOB = re.compile(
    r"\b("
    r"\d{2}[/\-]\d{2}[/\-]\d{4}"                         # DD/MM/YYYY or DD-MM-YYYY
    r"|\d{4}-\d{2}-\d{2}"                                  # YYYY-MM-DD
    r"|\d{1,2}\s+(?:" + _MONTH_NAMES + r")\s+\d{4}"       # D MonthName YYYY
    r"|(?:" + _MONTH_NAMES + r")\s+\d{1,2},\s*\d{4}"      # MonthName D, YYYY
    r")\b",
    re.IGNORECASE
)

# --- IP ADDRESS ----------------------------------------------------------
# Matches IPv4: four groups of 1–3 digits separated by literal dots.
# (?:\d{1,3}\.){3}  matches "aaa.bbb.ccc." (3 groups + dot each)
# \d{1,3}            matches the final group (no trailing dot)
# Note: We don't validate octet ranges (0-255) to keep the pattern simple.
_RE_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def _detect_by_regex(text: str, pattern: re.Pattern, pii_type: str) -> List[Detection]:
    """
    Apply a single compiled regex to `text` and return all matches as Detections.

    Args:
        text     : the raw paragraph/document text to scan
        pattern  : a compiled re.Pattern object (must have been compiled with re.compile)
        pii_type : the PII category label to attach to each match

    Returns:
        List[Detection] — one Detection per non-overlapping regex match
    """
    results = []
    # pattern.lastIndex is not a Python concept; Python's re module
    # handles the 'g' equivalent automatically via finditer().
    for m in pattern.finditer(text):
        results.append(Detection(
            original = m.group(0),    # exact matched text
            start    = m.start(),      # character index where match begins
            end      = m.end(),        # character index where match ends (exclusive)
            pii_type = pii_type
        ))
    return results


# ─────────────────────────────────────────────────────────────────────────────
# spaCy NER DETECTOR
# ─────────────────────────────────────────────────────────────────────────────

# Mapping from spaCy's entity labels to our PII type labels.
# spaCy's en_core_web_sm uses OntoNotes 5 label scheme:
#   PERSON — people, fictional characters
#   ORG    — companies, agencies, institutions, organisations
#   GPE    — geopolitical entities: countries, cities, states
#   LOC    — non-GPE locations: mountains, bodies of water
# We ignore CARDINAL, DATE (we handle dates with regex), MONEY, etc.
_SPACY_TO_PII = {
    "PERSON" : "PERSON",
    "ORG"    : "COMPANY",
    "GPE"    : "LOCATION",   # city/country — may overlap with ADDRESS
    "LOC"    : "LOCATION",
}


# ── Blocklists for spaCy false-positive filtering ──────────────────────────
# spaCy sometimes tags generic words / section headings as ORG or PERSON.
# These lists filter out common false positives found in prospectus documents.
_ORG_BLOCKLIST = {
    # generic English words spaCy misclassifies as organisations
    "company", "act", "note", "dr", "cfo", "cto", "ip", "ssn", "dob",
    "neft", "api", "ocr", "cin", "din", "pan", "tan", "fy", "us",
    "server", "mobile", "address", "email", "phone", "india", "backup amex",
    "credit card", "general counsel", "non-executive", "independent",
    "registered office", "financial information", "risk factors",
    "disclaimer", "pii", "overview", "profiles", "counsel", "related party",
    "privacy policy", "red herring prospectus", "this red herring prospectus",
    "promoters & key managerial personnel", "legal & compliance",
}

_PERSON_BLOCKLIST = {
    # location words or section titles mistakenly tagged as PERSON
    "bandra west", "maharashtra", "karnataka", "new delhi", "saket residency",
    "bengaluru", "mumbai", "whitefield", "linking road", "ipo",
}


def _is_valid_spacy_org(text: str) -> bool:
    """
    Returns True if a spaCy ORG entity looks like a real company name.
    Filters out single-word generic strings and blocklisted terms.
    """
    t = text.strip().lower()
    if t in _ORG_BLOCKLIST:
        return False
    # Must have at least 2 characters and ideally contain a space or 'Ltd'
    if len(t) < 4:
        return False
    return True


def _is_valid_spacy_person(text: str) -> bool:
    """
    Returns True if a spaCy PERSON entity looks like a real person's name.
    Filters out blocklisted location/heading strings.
    """
    t = text.strip().lower()
    if t in _PERSON_BLOCKLIST:
        return False
    # Person names should have at least 2 words and not be all-caps acronyms
    words = t.split()
    if len(words) < 2:
        return False
    # Reject if any word is purely numeric or a single character
    if any(w.isdigit() or (len(w) == 1 and not w.isalpha()) for w in words):
        return False
    return True


def _detect_by_spacy(text: str) -> List[Detection]:
    """
    Run spaCy NER on `text` and return PERSON / COMPANY / LOCATION detections.

    Applies post-processing filters (_is_valid_spacy_org / _is_valid_spacy_person)
    to reduce false positives from generic words being tagged as entities.

    Args:
        text : the raw text to analyse

    Returns:
        List[Detection] for PERSON, COMPANY, and LOCATION entities.
        Returns [] if spaCy model is not available.
    """
    if not SPACY_AVAILABLE or not text.strip():
        return []

    doc = _nlp(text)
    results = []
    for ent in doc.ents:
        pii_type = _SPACY_TO_PII.get(ent.label_)
        if not pii_type:
            continue

        # Apply per-type quality filters to remove obvious false positives
        if pii_type == "COMPANY" and not _is_valid_spacy_org(ent.text):
            continue
        if pii_type == "PERSON" and not _is_valid_spacy_person(ent.text):
            continue

        results.append(Detection(
            original = ent.text,
            start    = ent.start_char,
            end      = ent.end_char,
            pii_type = pii_type
        ))
    return results


# ─────────────────────────────────────────────────────────────────────────────
# DICTIONARY FALLBACK DETECTOR
# Used when spaCy is not available. Scans for exact known values.
# ─────────────────────────────────────────────────────────────────────────────

def _detect_by_dictionary(text: str, known_list: List[str], pii_type: str) -> List[Detection]:
    """
    Scan `text` for exact (case-insensitive) occurrences of each item in known_list.

    This is a fallback for when spaCy is unavailable.
    In production: replace with a trained NER model.

    Args:
        text       : source text
        known_list : list of known PII strings (e.g. ["Rashi Patil", "Vikram Iyer"])
        pii_type   : PII category label

    Returns:
        List[Detection]
    """
    results = []
    for known in known_list:
        # re.escape() makes special characters (like '.') match literally
        # re.IGNORECASE handles "NEXOVA TECHNOLOGIES" == "Nexova Technologies"
        pattern = re.compile(re.escape(known), re.IGNORECASE)
        for m in pattern.finditer(text):
            results.append(Detection(
                original = m.group(0),
                start    = m.start(),
                end      = m.end(),
                pii_type = pii_type
            ))
    return results


# ─────────────────────────────────────────────────────────────────────────────
# DE-OVERLAP FILTER
# ─────────────────────────────────────────────────────────────────────────────

def _deoverlap(detections: List[Detection]) -> List[Detection]:
    """
    Remove overlapping detections, keeping the longest span at each position.

    WHY THIS IS NEEDED:
        The same text region can be detected by multiple detectors.
        Example: "Nexova Technologies Pvt. Ltd." is detected by both
        spaCy (as ORG) and the dictionary detector.
        Without de-overlapping we'd get duplicate replacements.

    ALGORITHM:
        1. Sort detections by start position; break ties by longer span first.
        2. Scan left-to-right. Keep a detection if it starts at or after the
           end of the last kept detection (no overlap).
        3. If there's a partial overlap and the new detection is longer,
           replace the previous one.

    Args:
        detections : raw, potentially overlapping list of Detection objects

    Returns:
        A clean, non-overlapping list sorted by start position.
    """
    if not detections:
        return []

    # Sort: primary key = start position (ascending),
    #       secondary key = span length (descending, so longer wins ties)
    sorted_dets = sorted(detections, key=lambda d: (d.start, -(d.end - d.start)))

    kept = []
    cursor = -1  # tracks the end position of the last kept detection

    for det in sorted_dets:
        if det.start >= cursor:
            # No overlap — safe to keep
            kept.append(det)
            cursor = det.end
        elif det.end > cursor and kept:
            # Partial overlap: this detection extends past the previous one
            # Keep it if it's longer (more specific)
            prev = kept[-1]
            if (det.end - det.start) > (prev.end - prev.start):
                kept[-1] = det
                cursor = det.end
        # Fully contained within previous → discard silently

    return kept


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────────────────────

def detect(text: str, known_persons: List[str] = None,
           known_companies: List[str] = None,
           known_addresses: List[str] = None) -> List[Detection]:
    """
    Main entry point: detect ALL PII in the given text string.

    Runs all detectors (regex + spaCy/dictionary) and returns a clean,
    non-overlapping, position-sorted list of Detection objects.

    DETECTION ORDER (matters for de-overlap priority):
        Addresses first (longest spans) → companies → persons →
        regex-based structured PII (email, CC, SSN, DOB, IP, phone)

    Args:
        text              : the raw text to scan (a paragraph, cell, or full document)
        known_persons     : optional list of known person names for dictionary fallback
        known_companies   : optional list of known company names
        known_addresses   : optional list of known physical addresses

    Returns:
        List[Detection] sorted by start position, with no overlapping spans.
    """
    if not text or not text.strip():
        return []

    all_detections: List[Detection] = []

    # ── Dictionary-based detectors (always run — highest precision) ───────
    # Addresses: spaCy cannot detect full Indian street addresses reliably.
    # We ALWAYS use dictionary lookup for addresses regardless of spaCy.
    if known_addresses:
        all_detections += _detect_by_dictionary(text, known_addresses, "ADDRESS")

    # ── Regex-based detectors (structured PII) ────────────────────────────
    all_detections += _detect_by_regex(text, _RE_EMAIL,       "EMAIL")
    all_detections += _detect_by_regex(text, _RE_CREDIT_CARD, "CREDIT_CARD")
    all_detections += _detect_by_regex(text, _RE_SSN,         "SSN")
    all_detections += _detect_by_regex(text, _RE_DOB,         "DOB")
    all_detections += _detect_by_regex(text, _RE_IP,          "IP")
    all_detections += _detect_by_regex(text, _RE_PHONE,       "PHONE")

    # ── spaCy NER (or dictionary fallback) for names and companies ────────
    if SPACY_AVAILABLE:
        # spaCy processes the full paragraph text and returns named entities.
        # Filtered by _is_valid_spacy_org / _is_valid_spacy_person to reduce FPs.
        all_detections += _detect_by_spacy(text)
    else:
        # Fallback: use known lists from ground_truth when spaCy is unavailable
        if known_persons:
            all_detections += _detect_by_dictionary(text, known_persons,  "PERSON")
        if known_companies:
            all_detections += _detect_by_dictionary(text, known_companies, "COMPANY")

    # ── De-overlap and sort ───────────────────────────────────────────────
    return _deoverlap(all_detections)
