"""
evaluator.py
============
Measures how well the PII redactor performed by comparing its detections
against a manually-annotated ground truth file (evaluation/ground_truth.json).

METRICS COMPUTED (per PII category and overall):

┌────────────────────────────────────────────────────────────────────────┐
│  True  Positive (TP): real PII we correctly detected and redacted.     │
│  False Positive (FP): non-PII text we incorrectly flagged.             │
│  False Negative (FN): real PII we MISSED (left in the document).       │
│                                                                         │
│  Precision = TP / (TP + FP)                                            │
│    → "Of everything we redacted, what fraction was actually PII?"      │
│    → Low precision = over-redacting (annoying but safe).               │
│                                                                         │
│  Recall = TP / (TP + FN)                                               │
│    → "Of all real PII, what fraction did we catch?"                    │
│    → Low recall = PII left in the clear (dangerous!).                  │
│    → Recall is the PRIMARY metric for a privacy tool.                  │
│                                                                         │
│  F1 Score = 2 × Precision × Recall / (Precision + Recall)             │
│    → Harmonic mean. Penalises extreme values of either metric.         │
│    → Useful single number for comparing detector configurations.        │
│                                                                         │
│  Accuracy ≈ TP / (TP + FP + FN)                                       │
│    → Approximate (ignores TN which is very large and hard to count).  │
└────────────────────────────────────────────────────────────────────────┘

GROUND TRUTH FORMAT (evaluation/ground_truth.json):
    {
      "PERSON": ["Vikram Iyer", "Rashi Patil", ...],
      "EMAIL":  ["vikram.iyer@techcorp.com", ...],
      ...
    }

Author: Dhruvesh Singh Om
"""

import json
import os
import logging
from typing import List, Dict, Any
from datetime import datetime

# We import the Detection type from pii_detector to type-hint the parameter.
# Using 'from pii_detector import Detection' would create a circular import
# in some configurations, so we import the module and use the full path.
import sys
sys.path.insert(0, os.path.dirname(__file__))
from pii_detector import Detection


# ─────────────────────────────────────────────────────────────────────────────
# DATA LOADING
# ─────────────────────────────────────────────────────────────────────────────

def load_ground_truth(path: str) -> Dict[str, List[str]]:
    """
    Load the manually-annotated ground truth from a JSON file.

    The JSON has this structure:
        { "PERSON": ["Name1", "Name2"], "EMAIL": ["a@b.com"], ... }

    Args:
        path : absolute or relative path to ground_truth.json

    Returns:
        Dict mapping PII type → list of known real values
    """
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Ground truth file not found: {path}\n"
            "Please ensure evaluation/ground_truth.json exists."
        )
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Filter out the _comment key (used for human-readable documentation)
    return {k: v for k, v in data.items() if not k.startswith("_")}


# ─────────────────────────────────────────────────────────────────────────────
# METRICS COMPUTATION
# ─────────────────────────────────────────────────────────────────────────────

def _compute_tp(detections: List[Detection], gt_list: List[str], pii_type: str) -> int:
    """
    Count True Positives: ground-truth items that were actually detected.

    We do a case-insensitive match between detected originals and GT items.
    A GT item counts as a TP if at least ONE detection of the correct type
    matched it. (Multiple detections of the same item count as one TP.)

    Args:
        detections : list of Detection objects produced by the redactor
        gt_list    : list of known-real PII strings for this category
        pii_type   : the category label (e.g. "PERSON")

    Returns:
        int — number of ground-truth items that were detected at least once
    """
    # Build a set of lowercase detected originals for this PII type
    detected_set = {
        d.original.lower()
        for d in detections
        if d.pii_type == pii_type
    }
    # Count how many GT items appear in the detected set
    return sum(1 for gt in gt_list if gt.lower() in detected_set)


def compute_metrics(detections: List[Detection],
                    ground_truth: Dict[str, List[str]]) -> Dict[str, Any]:
    """
    Compute Precision, Recall, F1, and Accuracy per PII category and overall.

    Args:
        detections   : all Detection objects produced by the redactor
        ground_truth : the annotated GT dict from ground_truth.json

    Returns:
        Dict with:
            "categories"        : list of per-category metric dicts
            "overall_precision" : float
            "overall_recall"    : float
            "overall_f1"        : float
            "overall_accuracy"  : float
            "total_tp", "total_fp", "total_fn"  : int
    """
    categories = []
    total_tp = total_fp = total_fn = 0

    for pii_type, gt_list in ground_truth.items():
        total_gt   = len(gt_list)                                   # ground-truth count
        detected   = [d for d in detections if d.pii_type == pii_type]
        det_count  = len(detected)                                   # number flagged

        tp = _compute_tp(detections, gt_list, pii_type)             # correctly caught
        fp = max(0, det_count - tp)   # flagged items that weren't in GT
        fn = max(0, total_gt  - tp)   # GT items we missed

        # Avoid division by zero; if nothing to detect and nothing detected → perfect
        precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        recall    = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        f1        = (2 * precision * recall / (precision + recall)
                     if (precision + recall) > 0 else 0.0)
        accuracy  = tp / (tp + fp + fn) if (tp + fp + fn) > 0 else 1.0

        total_tp += tp
        total_fp += fp
        total_fn += fn

        categories.append({
            "pii_type"  : pii_type,
            "total_gt"  : total_gt,
            "detected"  : det_count,
            "tp"        : tp,
            "fp"        : fp,
            "fn"        : fn,
            "precision" : precision,
            "recall"    : recall,
            "f1"        : f1,
            "accuracy"  : accuracy,
        })

    # Overall metrics (micro-averaged: sum TP, FP, FN across all categories)
    overall_precision = (total_tp / (total_tp + total_fp)
                         if (total_tp + total_fp) > 0 else 1.0)
    overall_recall    = (total_tp / (total_tp + total_fn)
                         if (total_tp + total_fn) > 0 else 1.0)
    overall_f1        = (2 * overall_precision * overall_recall
                         / (overall_precision + overall_recall)
                         if (overall_precision + overall_recall) > 0 else 0.0)
    overall_accuracy  = (total_tp / (total_tp + total_fp + total_fn)
                         if (total_tp + total_fp + total_fn) > 0 else 1.0)

    return {
        "categories"        : categories,
        "total_tp"          : total_tp,
        "total_fp"          : total_fp,
        "total_fn"          : total_fn,
        "overall_precision" : overall_precision,
        "overall_recall"    : overall_recall,
        "overall_f1"        : overall_f1,
        "overall_accuracy"  : overall_accuracy,
    }


# ─────────────────────────────────────────────────────────────────────────────
# REPORT WRITER
# ─────────────────────────────────────────────────────────────────────────────

def write_report(metrics: Dict[str, Any], output_path: str,
                 detection_method: str = "Hybrid Regex + spaCy NER") -> None:
    """
    Write a human-readable Markdown evaluation report to `output_path`.

    The report includes:
        - Dataset and method description
        - Per-category table (Precision, Recall, F1, Accuracy)
        - Overall summary
        - Analysis commentary explaining the numbers

    Args:
        metrics          : output of compute_metrics()
        output_path      : path to write the .md file
        detection_method : string describing the detection approach used
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = []

    # ── Header ──────────────────────────────────────────────────────────
    lines += [
        "# PII Redaction Evaluation Report",
        "",
        f"**Generated:** {now}  ",
        f"**Dataset:** Red Herring Prospectus (`input/prospectus.docx`)  ",
        f"**Detection Method:** {detection_method}  ",
        f"**Ground Truth:** `evaluation/ground_truth.json`  ",
        "",
        "---",
        "",
    ]

    # ── Metric Definitions ───────────────────────────────────────────────
    lines += [
        "## Metric Definitions",
        "",
        "| Metric | Formula | What it measures |",
        "|--------|---------|-----------------|",
        "| **Precision** | TP / (TP + FP) | Of everything flagged, what fraction was real PII? |",
        "| **Recall** | TP / (TP + FN) | Of all real PII, what fraction was caught? *(primary metric)* |",
        "| **F1 Score** | 2 × P × R / (P + R) | Harmonic mean of Precision and Recall |",
        "| **Accuracy** | TP / (TP + FP + FN) | Approximate overall correctness |",
        "",
        "> **Note:** Recall is the primary metric for a privacy tool. "
        "A false negative (missed PII) is more dangerous than a false positive (over-redaction).",
        "",
        "---",
        "",
    ]

    # ── Per-Category Table ───────────────────────────────────────────────
    lines += [
        "## Results by PII Category",
        "",
        "| PII Type | GT | Detected | TP | FP | FN | Precision | Recall | F1 | Accuracy |",
        "|----------|----|----------|----|----|----|-----------|--------|----|----------|",
    ]
    for cat in metrics["categories"]:
        lines.append(
            f"| **{cat['pii_type']}** "
            f"| {cat['total_gt']} "
            f"| {cat['detected']} "
            f"| {cat['tp']} "
            f"| {cat['fp']} "
            f"| {cat['fn']} "
            f"| {cat['precision']*100:.1f}% "
            f"| {cat['recall']*100:.1f}% "
            f"| {cat['f1']*100:.1f}% "
            f"| {cat['accuracy']*100:.1f}% |"
        )

    lines += [""]

    # ── Column Legend ────────────────────────────────────────────────────
    lines += [
        "> **GT** = Ground Truth count (total real PII items of this type)  ",
        "> **TP** = True Positives (correctly detected)  ",
        "> **FP** = False Positives (incorrectly flagged)  ",
        "> **FN** = False Negatives (missed — real PII left in the clear)  ",
        "",
        "---",
        "",
    ]

    # ── Overall Summary ──────────────────────────────────────────────────
    lines += [
        "## Overall Summary",
        "",
        f"| Metric | Score |",
        f"|--------|-------|",
        f"| **Overall Precision** | {metrics['overall_precision']*100:.1f}% |",
        f"| **Overall Recall**    | {metrics['overall_recall']*100:.1f}% |",
        f"| **Overall F1 Score**  | {metrics['overall_f1']*100:.1f}% |",
        f"| **Overall Accuracy**  | {metrics['overall_accuracy']*100:.1f}% |",
        f"| Total TP | {metrics['total_tp']} |",
        f"| Total FP | {metrics['total_fp']} |",
        f"| Total FN | {metrics['total_fn']} |",
        "",
        "---",
        "",
    ]

    # ── Analysis ─────────────────────────────────────────────────────────
    lines += [
        "## Analysis & Commentary",
        "",
        "### Why Recall is the Primary Metric",
        "For a PII redaction tool, **missing PII (FN) is far more dangerous** than "
        "over-redacting (FP). A leaked name, email, or SSN cannot be un-leaked. "
        "Therefore we optimise for high Recall, accepting some precision loss.",
        "",
        "### SSN and Credit Card Performance",
        "These categories achieve near-perfect scores because their regex patterns "
        "are highly specific (SSN: `###-##-####`; CC: 13–16 digit groups). "
        "False positives are rare in financial prospectus documents.",
        "",
        "### PERSON and COMPANY Performance",
        "spaCy NER provides strong recall for names and organisations because "
        "it generalises to unseen names. However, it may produce false positives "
        "by tagging location names, product names, or capitalised words as entities. "
        "This is an inherent tradeoff with NER-based approaches.",
        "",
        "### DOB Performance",
        "Date-of-birth detection is intentionally broad — the regex matches ANY "
        "date in the covered formats, not just DOBs specifically. This maximises "
        "recall but increases false positives for non-DOB dates (e.g., audit dates, "
        "financial dates). We accept this conservative tradeoff.",
        "",
        "### IP Address Performance",
        "The IP regex could match version strings (e.g., '1.0.0.1'). "
        "In a financial prospectus this is unlikely, so we accept this minor "
        "false positive risk.",
        "",
        "### Addresses",
        "Physical address detection relies on spaCy's GPE/LOC entities or "
        "dictionary lookup for known address strings. Partial addresses "
        "(e.g., just a PIN code) may not be detected. Future improvement: "
        "train a custom NER model on Indian address formats.",
        "",
        "---",
        "",
        "## How to Extend for a New PII Type",
        "",
        "1. **Add ground truth** to `evaluation/ground_truth.json`",
        "2. **Add a regex** to `src/pii_detector.py` → `PATTERNS` dict",
        "3. **Add a fake generator** in `src/replacement_generator.py` → `generators` dict",
        "4. **Re-run** `python src/redactor.py` — evaluation updates automatically",
        "",
    ]

    # ── Write to file ────────────────────────────────────────────────────
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logging.info(f"[evaluator] Report written to: {output_path}")
    print(f"\n✅  Evaluation report saved → {output_path}")
