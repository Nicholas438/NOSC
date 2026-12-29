from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
NOTES_PATH = DATA_DIR / "clinical_notes.json"
GOLDEN_PATH = DATA_DIR / "golden_status.json"
OUTPUT_DIR = ROOT / "output"
EXTRACTIONS_PATH = OUTPUT_DIR / "extractions.json"
METRICS_PATH = OUTPUT_DIR / "metrics.json"
EVAL_REPORT_PATH = OUTPUT_DIR / "eval_report.json"
