"""List the model ids your Adaption AI key can use.  Run: python scripts/list_models.py"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import inbox_agent  # noqa: E402,F401  (loads .env)
from inbox_agent.openai_compat import list_models  # noqa: E402

key = os.environ.get("ADAPTION_API_KEY")
if not key:
    sys.exit("Set ADAPTION_API_KEY in .env first.")
base = os.environ.get("ADAPTION_BASE_URL", "https://api.prod.adaptionlabs.ai").rstrip("/") + "/api/v1"
for m in list_models(base, key):
    print(m)
