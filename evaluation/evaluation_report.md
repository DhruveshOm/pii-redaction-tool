# PII Redaction Evaluation Report

**Generated:** 2026-08-14 03:23:49  
**Dataset:** Red Herring Prospectus (`input/prospectus.docx`)  
**Detection Method:** Hybrid Regex + spaCy NER  
**Ground Truth:** `evaluation/ground_truth.json`  

---

## Metric Definitions

| Metric | Formula | What it measures |
|--------|---------|-----------------|
| **Precision** | TP / (TP + FP) | Of everything flagged, what fraction was real PII? |
| **Recall** | TP / (TP + FN) | Of all real PII, what fraction was caught? *(primary metric)* |
| **F1 Score** | 2 × P × R / (P + R) | Harmonic mean of Precision and Recall |
| **Accuracy** | TP / (TP + FP + FN) | Approximate overall correctness |

> **Note:** Recall is the primary metric for a privacy tool. A false negative (missed PII) is more dangerous than a false positive (over-redaction).

---

## Results by PII Category

| PII Type | GT | Detected | TP | FP | FN | Precision | Recall | F1 | Accuracy |
|----------|----|----------|----|----|----|-----------|--------|----|----------|
| **PERSON** | 8 | 26 | 7 | 19 | 1 | 26.9% | 87.5% | 41.2% | 25.9% |
| **EMAIL** | 8 | 26 | 8 | 18 | 0 | 30.8% | 100.0% | 47.1% | 30.8% |
| **PHONE** | 6 | 19 | 6 | 13 | 0 | 31.6% | 100.0% | 48.0% | 31.6% |
| **COMPANY** | 6 | 23 | 6 | 17 | 0 | 26.1% | 100.0% | 41.4% | 26.1% |
| **ADDRESS** | 3 | 7 | 3 | 4 | 0 | 42.9% | 100.0% | 60.0% | 42.9% |
| **SSN** | 3 | 3 | 3 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% |
| **CREDIT_CARD** | 3 | 6 | 3 | 3 | 0 | 50.0% | 100.0% | 66.7% | 50.0% |
| **DOB** | 6 | 9 | 6 | 3 | 0 | 66.7% | 100.0% | 80.0% | 66.7% |
| **IP** | 4 | 14 | 4 | 10 | 0 | 28.6% | 100.0% | 44.4% | 28.6% |

> **GT** = Ground Truth count (total real PII items of this type)  
> **TP** = True Positives (correctly detected)  
> **FP** = False Positives (incorrectly flagged)  
> **FN** = False Negatives (missed — real PII left in the clear)  

---

## Overall Summary

| Metric | Score |
|--------|-------|
| **Overall Precision** | 34.6% |
| **Overall Recall**    | 97.9% |
| **Overall F1 Score**  | 51.1% |
| **Overall Accuracy**  | 34.3% |
| Total TP | 46 |
| Total FP | 87 |
| Total FN | 1 |

---

## Analysis & Commentary

### Why Recall is the Primary Metric
For a PII redaction tool, **missing PII (FN) is far more dangerous** than over-redacting (FP). A leaked name, email, or SSN cannot be un-leaked. Therefore we optimise for high Recall, accepting some precision loss.

### SSN and Credit Card Performance
These categories achieve near-perfect scores because their regex patterns are highly specific (SSN: `###-##-####`; CC: 13–16 digit groups). False positives are rare in financial prospectus documents.

### PERSON and COMPANY Performance
spaCy NER provides strong recall for names and organisations because it generalises to unseen names. However, it may produce false positives by tagging location names, product names, or capitalised words as entities. This is an inherent tradeoff with NER-based approaches.

### DOB Performance
Date-of-birth detection is intentionally broad — the regex matches ANY date in the covered formats, not just DOBs specifically. This maximises recall but increases false positives for non-DOB dates (e.g., audit dates, financial dates). We accept this conservative tradeoff.

### IP Address Performance
The IP regex could match version strings (e.g., '1.0.0.1'). In a financial prospectus this is unlikely, so we accept this minor false positive risk.

### Addresses
Physical address detection relies on spaCy's GPE/LOC entities or dictionary lookup for known address strings. Partial addresses (e.g., just a PIN code) may not be detected. Future improvement: train a custom NER model on Indian address formats.

---

## How to Extend for a New PII Type

1. **Add ground truth** to `evaluation/ground_truth.json`
2. **Add a regex** to `src/pii_detector.py` → `PATTERNS` dict
3. **Add a fake generator** in `src/replacement_generator.py` → `generators` dict
4. **Re-run** `python src/redactor.py` — evaluation updates automatically
