# Puerta de entrada del RAG en Vercel. El código está en backend/ (vercel.json manda acá /api/rag/...).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app.main import app  # noqa: E402, F401
