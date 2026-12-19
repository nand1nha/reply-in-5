import os
from pathlib import Path


def _load_dotenv() -> None:
    """Read KEY=VALUE lines from the repo's .env (never committed) without overriding real env vars."""
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

from .agent import load_emails, load_profile, triage  # noqa: E402

__all__ = ["triage", "load_emails", "load_profile"]
