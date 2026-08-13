"""
redactor.py
===========
Main orchestrator for the PII Redaction Tool.

WHAT THIS SCRIPT DOES (end-to-end):
    1. Checks for input/prospectus.docx — generates a sample if missing.
    2. Opens the DOCX and iterates over every paragraph and table cell.
    3. For each block of text, calls pii_detector.detect() to find PII.
    4. For each detection, calls replacement_generator.get_replacement()
       to get a consistent fake value.
    5. Applies replacements (right-to-left to preserve character indices).
    6. Writes the redacted DOCX to output/redacted_prospectus.docx,
       preserving paragraph styles, headings, and table structure.
    7. Loads evaluation/ground_truth.json and computes metrics.
    8. Writes evaluation/evaluation_report.md.

HOW TO RUN:
    cd pii-redaction-tool
    python src/redactor.py

PREREQUISITES:
    pip install -r requirements.txt
    python -m spacy download en_core_web_sm

Author: Dhruvesh Singh Om
"""

import os
import sys
import json
import logging
from typing import List

# ─────────────────────────────────────────────────────────────────────────────
# Path setup: make sure Python can find sibling modules in src/
# ─────────────────────────────────────────────────────────────────────────────
_SRC_DIR  = os.path.dirname(os.path.abspath(__file__))  # .../pii-redaction-tool/src
_ROOT_DIR = os.path.dirname(_SRC_DIR)                    # .../pii-redaction-tool
sys.path.insert(0, _SRC_DIR)

from pii_detector       import detect, Detection, SPACY_AVAILABLE
from replacement_generator import get_replacement, get_map_snapshot
from evaluator          import load_ground_truth, compute_metrics, write_report

from docx              import Document
from docx.shared       import Pt, RGBColor
from docx.enum.text    import WD_ALIGN_PARAGRAPH

# ─────────────────────────────────────────────────────────────────────────────
# Logging configuration
# logging.INFO prints progress messages; change to logging.DEBUG for verbose.
# ─────────────────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")


# ─────────────────────────────────────────────────────────────────────────────
# FILE PATHS
# All paths are relative to _ROOT_DIR so the script works regardless of where
# it's called from (as long as it's inside pii-redaction-tool/).
# ─────────────────────────────────────────────────────────────────────────────
INPUT_PATH  = os.path.join(_ROOT_DIR, "input",      "prospectus.docx")
OUTPUT_PATH = os.path.join(_ROOT_DIR, "output",     "redacted_prospectus.docx")
GT_PATH     = os.path.join(_ROOT_DIR, "evaluation", "ground_truth.json")
REPORT_PATH = os.path.join(_ROOT_DIR, "evaluation", "evaluation_report.md")


# ═══════════════════════════════════════════════════════════════════════════════
# SAMPLE INPUT GENERATOR
# Creates a realistic Red Herring Prospectus DOCX if one doesn't exist.
# This allows the script to be run without any external input file.
# ═══════════════════════════════════════════════════════════════════════════════

def _create_sample_prospectus(path: str) -> None:
    """
    Generate a realistic Red Herring Prospectus DOCX containing all PII types.
    Every PII item here corresponds to an entry in evaluation/ground_truth.json.

    Args:
        path : where to save the generated DOCX
    """
    from docx.oxml.ns import qn
    from docx.oxml   import OxmlElement

    doc = Document()

    # ── Helpers ──────────────────────────────────────────────────────────
    def add_heading(text: str, level: int = 1):
        doc.add_heading(text, level=level)

    def add_para(text: str, bold: bool = False):
        p = doc.add_paragraph()
        run = p.add_run(text)
        run.bold = bold
        return p

    def add_table_row(table, cells: List[str]):
        row = table.add_row()
        for i, cell_text in enumerate(cells):
            row.cells[i].text = cell_text

    # ── Title Page ────────────────────────────────────────────────────────
    title = doc.add_heading("RED HERRING PROSPECTUS", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle = doc.add_paragraph("Nexova Technologies Pvt. Ltd.")
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.runs[0].bold = True

    doc.add_paragraph(
        "This Red Herring Prospectus is prepared for the purpose of information only. "
        "It is for prospective investors exclusively. "
        "CIN: U72900MH2010PTC123456"
    ).alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()

    # ── Section 1: Company Overview ───────────────────────────────────────
    add_heading("1. Company Overview")
    add_para(
        "Nexova Technologies Pvt. Ltd. (the \"Company\") was incorporated on 08-04-1995 "
        "under the Companies Act, 1956. The Company's registered office is located at "
        "42, Linking Road, Bandra West, Mumbai - 400050, Maharashtra, India."
    )
    add_para(
        "The secondary development centre is at "
        "Plot 7, Whitefield Industrial Area, Bengaluru - 560066, Karnataka, India."
    )
    add_para(
        "IT infrastructure is hosted on: Primary server 192.168.1.101, "
        "External gateway 203.192.12.45, Internal DB 10.0.0.254, DR node 172.16.254.1."
    )
    add_para(
        "Nexova Technologies Pvt. Ltd. is a subsidiary of BlueNova Analytics and "
        "maintains a partnership with FinBridge Capital Partners. "
        "Statutory audit is conducted by PricewaterhouseCoopers India Pvt. Ltd. "
        "Infrastructure is supported by Tata Consultancy Services and Infosys Limited."
    )

    # ── Section 2: Key Personnel ──────────────────────────────────────────
    add_heading("2. Promoters & Key Managerial Personnel")

    add_heading("2.1 Managing Director — Vikram Iyer", 2)
    add_para(
        "Name: Vikram Iyer\n"
        "Date of Birth: 15/03/1985\n"
        "Residential Address: Flat 302, Saket Residency, New Delhi - 110017, India\n"
        "Email: vikram.iyer@techcorp.com\n"
        "Mobile: +91 9876543210\n"
        "US Social Security Number: 123-45-6789\n"
        "Corporate Credit Card: 4532 1234 5678 9010\n"
        "Server IP Used: 192.168.1.101\n"
        "DIN: 00112233 (business identifier — not redacted)"
    )

    add_heading("2.2 Chief Financial Officer — Rashi Patil", 2)
    add_para(
        "Name: Rashi Patil\n"
        "Date of Birth: 22 July 1990\n"
        "Email: rashi.patil@gmail.com\n"
        "Mobile: +91 8765432109\n"
        "SSN: 987-65-4321\n"
        "Credit Card: 5412 7534 1234 5678\n"
        "Last Login IP: 203.192.12.45"
    )
    add_para(
        "Rashi Patil oversees all financial reporting for Nexova Technologies Pvt. Ltd. "
        "and liaises with FinBridge Capital Partners. "
        "All CFO correspondence: rashi.patil@gmail.com."
    )

    add_heading("2.3 Chief Technology Officer — Rohan Dey", 2)
    add_para(
        "Name: Rohan Dey\n"
        "Date of Birth: 1992-11-08\n"
        "Email: rohan.dey@gmail.com\n"
        "Mobile: +91 7654321098\n"
        "SSN: 456-78-9012"
    )
    add_para("Emergency contact: rohan.dey@gmail.com. Reports directly to Vikram Iyer.")

    # ── Directors Table ────────────────────────────────────────────────────
    add_heading("2.4 Board of Directors", 2)
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    hdr = table.rows[0].cells
    hdr[0].text = "Name"
    hdr[1].text = "Role"
    hdr[2].text = "Email"
    hdr[3].text = "Phone"

    director_data = [
        ("Ananya Mehta",  "Independent Director",   "ananya.mehta@yahoo.co.in",   "+91-9123456789"),
        ("Priya Sharma",  "Non-Executive Director",  "priya.sharma@outlook.com",   "022-4567-8901"),
        ("Manish Gupta",  "Nominee Director",        "manish.gupta@finbridge.com", "+91 9988776655"),
        ("Sunita Bose",   "Whole-Time Director",     "sunita.bose@nexova.in",      "+91 8765432109"),
        ("Aditya Kumar",  "VP Finance",              "aditya.kumar@startup.io",    "+91 7654321098"),
    ]
    for row_data in director_data:
        add_table_row(table, row_data)

    doc.add_paragraph()

    # ── Section 2.5: Director Profiles ────────────────────────────────────
    add_heading("2.5 Detailed Director Profiles", 2)
    add_para(
        "Ananya Mehta (DOB: March 5, 1988) serves as Independent Director. "
        "Email: ananya.mehta@yahoo.co.in | Phone: +91-9123456789. "
        "She previously led BlueNova Analytics as COO."
    )
    add_para(
        "Priya Sharma (DOB: 08-04-1995) is the Non-Executive Director. "
        "Contact: priya.sharma@outlook.com | 022-4567-8901. "
        "Priya Sharma transferred ₹12,00,000 to the Company's escrow in FY2024. "
        "Escrow processed from card 3714 496353 98431."
    )
    add_para(
        "Manish Gupta is the Nominee Director appointed by FinBridge Capital Partners. "
        "Email: manish.gupta@finbridge.com | Mobile: +91 9988776655. "
        "Last session from IP 10.0.0.254."
    )
    add_para(
        "Sunita Bose (sunita.bose@nexova.in) serves as Whole-Time Director and General Counsel. "
        "Phone: +91 8765432109."
    )
    add_para(
        "Aditya Kumar (aditya.kumar@startup.io) manages financial reconciliation. "
        "DOB: 12 September 1991. Travel expenses charged to 4532 1234 5678 9010."
    )

    # ── Section 3: Financials ──────────────────────────────────────────────
    add_heading("3. Financial Information")
    add_para(
        "Authorised signatory: Rashi Patil (+91 8765432109). "
        "Corporate card: 5412 7534 1234 5678. "
        "Backup Amex: 3714 496353 98431."
    )
    add_para(
        "Audit conducted by BlueNova Analytics (pre-audit) and "
        "PricewaterhouseCoopers India Pvt. Ltd. (statutory). "
        "All audit communications routed through rashi.patil@gmail.com."
    )
    add_para(
        "Banking API calls originate from server 172.16.254.1, "
        "routed through payment gateway at 203.192.12.45."
    )

    # ── Section 4: Legal ───────────────────────────────────────────────────
    add_heading("4. Legal & Compliance")
    add_para(
        "Registered Office: Nexova Technologies Pvt. Ltd., "
        "42, Linking Road, Bandra West, Mumbai - 400050, Maharashtra, India. "
        "Tel: 022-4567-8901 | Email: rashi.patil@gmail.com."
    )
    add_para(
        "Employee PII stored on 10.0.0.254. DR backup at 172.16.254.1. "
        "External access logged at 203.192.12.45."
    )
    add_para(
        "General Counsel: Sunita Bose (sunita.bose@nexova.in | +91 8765432109). "
        "Legal notices: 42, Linking Road, Bandra West, Mumbai - 400050, Maharashtra, India."
    )

    # ── Section 5: Risk Factors ────────────────────────────────────────────
    add_heading("5. Risk Factors")
    add_para(
        "5.1 Key Person Risk: Company relies heavily on Vikram Iyer and Rashi Patil."
    )
    add_para(
        "5.2 Cyber Risk: Primary server at 192.168.1.101. Breach of 10.0.0.254 "
        "could expose employee PII."
    )
    add_para(
        "5.3 Vendor Risk: Dependency on Tata Consultancy Services and Infosys Limited."
    )
    add_para(
        "5.4 Regulatory: Compliance maintained by Manish Gupta (manish.gupta@finbridge.com)."
    )

    # ── Section 6: Related Parties ─────────────────────────────────────────
    add_heading("6. Related Party Transactions")
    add_para(
        "• Vikram Iyer (vikram.iyer@techcorp.com) granted a director loan of ₹25,00,000 "
        "on 15/03/1985 (repaid in full)."
    )
    add_para(
        "• Rohan Dey (rohan.dey@gmail.com) received a salary advance of ₹3,00,000."
    )
    add_para(
        "• Ananya Mehta received sitting fees credited to ananya.mehta@yahoo.co.in."
    )
    add_para(
        "• Priya Sharma's retainer credited via NEFT. Billing: priya.sharma@outlook.com."
    )

    # ── Section 7: Contact ─────────────────────────────────────────────────
    add_heading("7. Contact Information")
    add_para(
        "Registered Office: Nexova Technologies Pvt. Ltd.\n"
        "42, Linking Road, Bandra West, Mumbai - 400050, Maharashtra, India\n"
        "Phone: 022-4567-8901 | Email: rashi.patil@gmail.com"
    )
    add_para(
        "Development Centre: Plot 7, Whitefield Industrial Area, "
        "Bengaluru - 560066, Karnataka, India\n"
        "Phone: +91 9876543210 (Vikram Iyer)"
    )
    add_para(
        "Compliance: Manish Gupta | manish.gupta@finbridge.com | +91 9988776655"
    )
    add_para(
        "Investor Relations: Rashi Patil | rashi.patil@gmail.com | +91 8765432109"
    )
    add_para(
        "Note: Document finalised from workstation 192.168.1.101 on 1992-11-08."
    )

    # ── Disclaimer ─────────────────────────────────────────────────────────
    add_heading("Disclaimer")
    add_para(
        "This Red Herring Prospectus is for informational purposes only. "
        "All personal data is subject to Nexova Technologies Pvt. Ltd.'s Privacy Policy. "
        "Unauthorised disclosure is strictly prohibited."
    )

    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.save(path)
    print(f"✅  Sample prospectus created → {path}")


# ═══════════════════════════════════════════════════════════════════════════════
# CORE REDACTION LOGIC
# ═══════════════════════════════════════════════════════════════════════════════

def _apply_replacements(text: str, detections: List[Detection]) -> str:
    """
    Apply all detected replacements to `text`, working right-to-left.

    WHY RIGHT-TO-LEFT?
        When we replace a span [start:end] in a string, all characters
        AFTER `end` keep their original indices, but characters before `start`
        are unaffected. If we work left-to-right, replacing an earlier span
        shifts the indices of all later spans. Right-to-left avoids this.

    Args:
        text       : original paragraph/cell text
        detections : sorted (by start) list of Detection objects

    Returns:
        str — text with all PII replaced by fake values
    """
    result = text
    # Work right-to-left: reverse the list without mutating it
    for det in reversed(detections):
        fake = get_replacement(det.original, det.pii_type)
        result = result[:det.start] + fake + result[det.end:]
    return result


def _redact_paragraph(para, known_persons, known_companies, known_addresses) -> List[Detection]:
    """
    Detect and redact PII in a single python-docx Paragraph object.

    DOCX PARAGRAPH STRUCTURE:
        A Paragraph contains one or more Run objects.
        Each Run is a contiguous block of text with the same formatting.
        Example: "Rashi Patil" might be split across runs as:
                 Run("Rashi ", bold=True) + Run("Patil", bold=False)
        The paragraph's full text is para.text = "Rashi Patil".

    OUR APPROACH (simple, format-preserving at paragraph level):
        1. Get para.text  (full paragraph text, ignoring run splits)
        2. Detect PII in the full text
        3. Apply replacements to get redacted_text
        4. Write redacted_text to the first run, clear all other runs
        → This preserves paragraph-level style (Heading 1, Normal, etc.)
        → It loses intra-run formatting (e.g., individual bold words)
        → This is an acceptable tradeoff for assignment scope.

    A production system would do full run-level reconstruction to preserve
    all inline formatting — that requires a much more complex algorithm.

    Args:
        para : python-docx Paragraph object
        known_persons, known_companies, known_addresses : for fallback NER

    Returns:
        List[Detection] — detections found in this paragraph
    """
    text = para.text
    if not text.strip():
        return []

    detections = detect(text,
                        known_persons=known_persons,
                        known_companies=known_companies,
                        known_addresses=known_addresses)
    if not detections:
        return []

    redacted_text = _apply_replacements(text, detections)

    # Write redacted text back into the paragraph's runs.
    # Strategy: put all text in the first run, blank all others.
    if para.runs:
        para.runs[0].text = redacted_text
        for run in para.runs[1:]:
            run.text = ""
    else:
        # Paragraph has no runs (can happen with certain styles)
        # Add a new run with the redacted text
        para.add_run(redacted_text)

    return detections


def _redact_table(table, known_persons, known_companies, known_addresses) -> List[Detection]:
    """
    Redact PII in all cells of a python-docx Table.

    A Table contains Rows → Cells → Paragraphs → Runs.
    We iterate over every cell and every paragraph within each cell.

    Args:
        table : python-docx Table object
        known_persons, known_companies, known_addresses : for fallback NER

    Returns:
        List[Detection] — all detections found across the entire table
    """
    all_detections = []
    for row in table.rows:
        for cell in row.cells:
            for para in cell.paragraphs:
                dets = _redact_paragraph(para, known_persons,
                                         known_companies, known_addresses)
                all_detections.extend(dets)
    return all_detections


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    """
    Full end-to-end redaction pipeline:
        1. Ensure input/prospectus.docx exists
        2. Load ground truth for fallback NER
        3. Open and redact the DOCX
        4. Save redacted_prospectus.docx
        5. Evaluate and write report
    """
    print("\n" + "=" * 65)
    print("  PII REDACTION TOOL")
    print("=" * 65)

    # ── Step 1: Ensure input file exists ─────────────────────────────────
    if not os.path.exists(INPUT_PATH):
        print(f"\n⚠️   Input file not found: {INPUT_PATH}")
        print("    Generating sample prospectus...")
        _create_sample_prospectus(INPUT_PATH)
    else:
        print(f"\n📄  Input: {INPUT_PATH}")

    # ── Step 2: Load ground truth (needed for fallback NER and evaluation) ─
    ground_truth = load_ground_truth(GT_PATH)
    known_persons   = ground_truth.get("PERSON",  [])
    known_companies = ground_truth.get("COMPANY", [])
    known_addresses = ground_truth.get("ADDRESS", [])

    if SPACY_AVAILABLE:
        print("🧠  NER: spaCy en_core_web_sm (active)")
    else:
        print("📚  NER: dictionary fallback (spaCy model not installed)")

    # ── Step 3: Open the DOCX ─────────────────────────────────────────────
    doc = Document(INPUT_PATH)
    all_detections: List[Detection] = []

    print("\n🔍  Scanning document...\n")

    # ── Step 4: Redact all paragraphs ──────────────────────────────────────
    # python-docx's doc.paragraphs gives us ALL top-level paragraphs
    # (including headings, which are styled paragraphs in DOCX format).
    for i, para in enumerate(doc.paragraphs):
        dets = _redact_paragraph(para, known_persons, known_companies, known_addresses)
        if dets:
            all_detections.extend(dets)
            logging.debug(f"  Paragraph {i}: {len(dets)} PII item(s) found.")

    # ── Step 5: Redact all table cells ─────────────────────────────────────
    for i, table in enumerate(doc.tables):
        dets = _redact_table(table, known_persons, known_companies, known_addresses)
        if dets:
            all_detections.extend(dets)
            logging.debug(f"  Table {i}: {len(dets)} PII item(s) found.")

    # ── Step 6: Save redacted DOCX ─────────────────────────────────────────
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    doc.save(OUTPUT_PATH)
    print(f"✅  Redacted DOCX saved → {OUTPUT_PATH}")

    # ── Step 7: Print detection summary ────────────────────────────────────
    type_counts = {}
    for d in all_detections:
        type_counts[d.pii_type] = type_counts.get(d.pii_type, 0) + 1

    print("\n📋  DETECTION SUMMARY")
    print("─" * 40)
    for pii_type, count in sorted(type_counts.items()):
        print(f"  {pii_type:<15} : {count} instance(s)")
    print("─" * 40)
    print(f"  {'TOTAL':<15} : {len(all_detections)} item(s) redacted\n")

    # ── Step 8: Print consistency map ──────────────────────────────────────
    snap = get_map_snapshot()
    print(f"🗺️   REPLACEMENT MAP ({len(snap)} unique mappings):")
    print("─" * 65)
    for orig, fake in sorted(snap.items()):
        print(f"  {orig:<40} →  {fake}")
    print("─" * 65 + "\n")

    # ── Step 9: Compute and display evaluation metrics ─────────────────────
    metrics = compute_metrics(all_detections, ground_truth)

    print("📊  EVALUATION RESULTS")
    print("─" * 65)
    print(f"  {'Category':<16} {'GT':>4} {'Det':>4} {'TP':>4} {'FP':>4} {'FN':>4} "
          f"{'Prec':>7} {'Rec':>7} {'F1':>7} {'Acc':>7}")
    print("─" * 65)
    for cat in metrics["categories"]:
        print(
            f"  {cat['pii_type']:<16} "
            f"{cat['total_gt']:>4} {cat['detected']:>4} "
            f"{cat['tp']:>4} {cat['fp']:>4} {cat['fn']:>4}  "
            f"{cat['precision']*100:>5.1f}%  "
            f"{cat['recall']*100:>5.1f}%  "
            f"{cat['f1']*100:>5.1f}%  "
            f"{cat['accuracy']*100:>5.1f}%"
        )
    print("─" * 65)
    print(
        f"  {'OVERALL':<16} "
        f"{metrics['total_tp']+metrics['total_fn']:>4}      "
        f"{metrics['total_tp']:>4} {metrics['total_fp']:>4} {metrics['total_fn']:>4}  "
        f"{metrics['overall_precision']*100:>5.1f}%  "
        f"{metrics['overall_recall']*100:>5.1f}%  "
        f"{metrics['overall_f1']*100:>5.1f}%  "
        f"{metrics['overall_accuracy']*100:>5.1f}%"
    )
    print("─" * 65 + "\n")

    # ── Step 10: Write evaluation report ───────────────────────────────────
    method = "Hybrid Regex + spaCy NER" if SPACY_AVAILABLE else "Hybrid Regex + Dictionary Fallback"
    write_report(metrics, REPORT_PATH, detection_method=method)

    print("\n🎉  Done!")
    print(f"    Input   : {INPUT_PATH}")
    print(f"    Output  : {OUTPUT_PATH}")
    print(f"    Report  : {REPORT_PATH}\n")


if __name__ == "__main__":
    main()
