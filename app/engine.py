"""The Streamlit app uses the shared service layer (src/service/engine.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service.engine import *  # noqa: E402,F401,F403
from service.engine import _bm25  # noqa: E402,F401
