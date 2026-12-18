import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
MODELS = ROOT / "models"
RUNBOOKS = ROOT / "runbooks"
TRACES = ROOT / "traces"
MANDATES = Path(__file__).parent / "guard" / "mandates.yaml"

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
MIN_CONFIDENCE = float(os.getenv("MIN_CONFIDENCE", "0.7"))
