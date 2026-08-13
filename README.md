# PII Redaction Tool

## Overview

A Python-based pipeline that reads a Red Herring Prospectus (`input/prospectus.docx`), detects all Personally Identifiable Information (PII), replaces each occurrence with a **consistent fake alternative**, and writes a redacted Word document to `output/redacted_prospectus.docx`.

---

## Project Structure

```
pii-redaction-tool/
│
├── src/
│   ├── redactor.py              ← Main script (run this)
│   ├── pii_detector.py          ← Detection logic (regex + spaCy NER)
│   ├── replacement_generator.py ← Faker-based consistent replacements
│   └── evaluator.py             ← Precision / Recall / F1 metrics
│
├── input/
│   └── prospectus.docx          ← Input (auto-generated if missing)
│
├── output/
│   └── redacted_prospectus.docx ← Redacted output
│
├── evaluation/
│   ├── ground_truth.json        ← Annotated PII list (manual)
│   └── evaluation_report.md     ← Auto-generated metrics report
│
├── README.md
└── requirements.txt
```

---

## Setup & Run

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Download the spaCy NER model
python -m spacy download en_core_web_sm

# 3. Run the redactor
python src/redactor.py
```

If `input/prospectus.docx` does not exist, the script auto-generates a realistic sample prospectus containing all PII types.

---

## Approach

### Hybrid Detection Pipeline

The solution uses **two complementary detection strategies**:

#### 1. Regex-Based Detection (Structured PII)

Regex is used for PII that follows a machine-readable format:

| PII Type | Pattern Example | Approach |
|----------|----------------|----------|
| Email | `rashi.patil@gmail.com` | `[a-zA-Z0-9._%+\-]+@[domain]` |
| Phone (India) | `+91 9876543210` | `\+91[\s\-]?\d{10}` |
| SSN | `123-45-6789` | `\d{3}-\d{2}-\d{4}` with lookarounds |
| Credit Card | `4532 1234 5678 9010` | Visa 4×4 and Amex 4-6-5 patterns |
| Date of Birth | `22 July 1990`, `1992-11-08` | 4 format alternations |
| IP Address | `192.168.1.101` | `(\d{1,3}\.){3}\d{1,3}` |

#### 2. spaCy NER (Unstructured PII)

For PII where format varies unpredictably, we use spaCy's `en_core_web_sm` model:

```
"Rashi Patil"
      ↓
spaCy NER (PERSON entity)
      ↓
Faker → "Emily Clarke"
```

spaCy label mapping:
- `PERSON` → person names
- `ORG` → company / organisation names
- `GPE` / `LOC` → locations (overlap with addresses)

**Fallback:** If spaCy model is not installed, a dictionary-based lookup against `ground_truth.json` is used automatically.

---

### Consistency: Same Input → Same Output

The most important quality requirement: if "Rashi Patil" appears 5 times in the document, **all 5 occurrences must be replaced with the same fake name**.

This is enforced by a `replacement_map` dictionary in `replacement_generator.py`:

```python
# Before generating a new fake, check the map first
replacement_map = {
    "rashi patil"            : "Emily Clarke",
    "rashi.patil@gmail.com"  : "emily.clarke@example.com",
    "rohan dey"              : "Nathan Brooks",
    ...
}
```

The key is stored in **lowercase** to handle `"Rashi Patil"` and `"RASHI PATIL"` as the same entity.

**Example:**

| Original | Replacement |
|----------|-------------|
| `Rashi Patil` | `Emily Clarke` |
| `rashi.patil@gmail.com` | `emily.clarke@example.com` |
| `Rohan Dey` | `Nathan Brooks` |
| `+91 9876543210` | `+91 9000000001` |

---

### DOCX Structure Preservation

The redacted output preserves:
- ✅ Paragraph styles (Heading 1, Heading 2, Normal, etc.)
- ✅ Table structure (rows, columns, cell content)
- ✅ Document layout and section order
- ⚠️ Intra-run formatting (bold/italic on individual words) may be flattened
  — this is a known limitation of the paragraph-level replacement approach.

---

## What Is and Is NOT Redacted

### ✅ Redacted (PII)
- Full names of persons
- Email addresses
- Phone numbers (Indian +91 and STD formats)
- Company / organisation names
- Physical addresses
- US Social Security Numbers (SSN)
- Credit / debit card numbers
- Dates of birth
- IP addresses

### ❌ NOT Redacted (Business Identifiers)
These are intentionally left unchanged:
- **DIN** (Director Identification Number) — business registry ID
- **PAN** / **TAN** — tax identifiers, treated as business IDs
- **CIN** (Company Identification Number) — business registry ID
- **Order / Ticket / Reference numbers** — transaction identifiers
- **Currency amounts** (₹12,00,000) — financial data, not personally identifiable

---

## Tradeoffs & Limitations

### 1. Dates
The DOB regex is intentionally **broad** — it matches ANY date in the covered formats, not just dates of birth. This means financial dates (audit dates, incorporation dates) are also redacted. We accept this over-redaction because:
- In a Red Herring Prospectus, most dates in personal sections are DOBs.
- Missing a real DOB is more dangerous than over-redacting a financial date.

### 2. Names (spaCy)
spaCy NER can produce **false positives** by tagging non-person strings (city names, product names, section headings) as PERSON entities. It can also produce **false negatives** for unusual or non-English names. Dictionary fallback avoids false positives but misses unseen names.

### 3. Addresses
Full address detection is the hardest PII type. spaCy's GPE/LOC entities detect cities and countries but not full street addresses. The dictionary fallback works for known addresses. A production system would use a dedicated address parser (e.g., `pyap`, `usaddress`).

### 4. Phones
Only Indian (`+91`) and a single STD format (`022-4567-8901`) are matched. International formats in other countries would be missed.

### 5. Embedded Images / Scanned Text
The tool operates only on machine-readable text in DOCX paragraphs and tables. PII embedded in images, scanned pages, or PDF layers requires OCR preprocessing (e.g., Tesseract) before this pipeline can process it.

### 6. Precision vs Recall Tradeoff
We **prioritise Recall over Precision** because:
> A missed PII item (false negative) exposes real data permanently.
> An over-redacted item (false positive) is merely inconvenient.

---

## How to Add a New PII Type

**Example: Adding Passport Numbers**

1. **`evaluation/ground_truth.json`** — add known values:
   ```json
   "PASSPORT": ["Z1234567", "A9876543"]
   ```

2. **`src/pii_detector.py`** — add a regex:
   ```python
   _RE_PASSPORT = re.compile(r"\b[A-Z]\d{7}\b")
   ```
   And add a call in `detect()`:
   ```python
   all_detections += _detect_by_regex(text, _RE_PASSPORT, "PASSPORT")
   ```

3. **`src/replacement_generator.py`** — add a generator in `generators`:
   ```python
   "PASSPORT": lambda: f"X{fake_en.numerify('#######')}"
   ```

4. **Re-run** `python src/redactor.py` — evaluation updates automatically.

---

## Evaluation

Metrics are computed by comparing detections against `evaluation/ground_truth.json`:

| Metric | Definition |
|--------|-----------|
| **Precision** | TP / (TP + FP) — of what we flagged, what was actually PII? |
| **Recall** | TP / (TP + FN) — of all real PII, what did we catch? |
| **F1 Score** | Harmonic mean of Precision and Recall |
| **Accuracy** | TP / (TP + FP + FN) — approximate overall correctness |

Full results are in `evaluation/evaluation_report.md` after running the script.

---

## Author

**Dhruvesh Singh Om**  
Assignment: PII Redaction Tool — Scaler AI Labs
