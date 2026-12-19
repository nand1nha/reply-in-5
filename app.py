"""Inbox demo server (standard library only).

  python app.py                  # http://localhost:8000
  python app.py --backend rules  # force offline mode
  python app.py --fresh          # ignore the saved triage cache

With an LLM engine, the whole inbox is processed in the background on start
(a few emails in parallel) and saved to .cache/, so the demo is instant next time.
"""
from __future__ import annotations

import argparse
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from inbox_agent import load_emails, load_profile, triage
from inbox_agent.agent import backend_name

STATIC = Path(__file__).resolve().parent / "static"
PROFILE = load_profile()
EMAILS = load_emails()
CACHE: dict[str, dict] = {}
BACKEND = "auto"
LOCK = threading.Lock()
PROGRESS = {"done": 0, "total": 0, "running": False}
INTERACTIVE = threading.Event()  # cleared while someone is waiting on a click
INTERACTIVE.set()
CACHE_FILE: Path | None = None


def _save_cache():
    if CACHE_FILE:
        CACHE_FILE.parent.mkdir(exist_ok=True)
        CACHE_FILE.write_text(json.dumps(CACHE, ensure_ascii=False))


def warm_up(workers: int):
    """Triage the whole inbox with the LLM in the background."""
    todo = [e for e in EMAILS if e["id"] not in CACHE]
    PROGRESS.update(done=len(EMAILS) - len(todo), total=len(EMAILS), running=bool(todo))
    if not todo:
        return

    def one(e):
        INTERACTIVE.wait()  # let clicked/pasted emails jump the queue
        t = triage(e, PROFILE, backend=BACKEND)
        with LOCK:
            if not t.get("warnings"):  # only keep real LLM results
                CACHE[e["id"]] = t
                _save_cache()
            PROGRESS["done"] += 1
        print(f"[inbox] processed {PROGRESS['done']}/{PROGRESS['total']}: {e['id']} -> {t['recommended_action']}", flush=True)

    def run():
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(one, todo))
        PROGRESS["running"] = False
        print("[inbox] all emails processed", flush=True)

    threading.Thread(target=run, daemon=True).start()


def public(e: dict) -> dict:
    return {k: v for k, v in e.items() if k != "expected"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser left (e.g. you clicked another email); nothing to do

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/emails":
            # fast first paint: rule-based triage for the list, Claude on open
            rows = []
            for e in EMAILS:
                t = CACHE.get(e["id"]) or triage(e, PROFILE, backend="rules")
                rows.append({"email": public(e), "triage": t, "expected": e.get("expected"), "refined": e["id"] in CACHE})
            return self._json({"emails": rows, "engine": backend_name(BACKEND), "creator": PROFILE["name"],
                               "progress": PROGRESS})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path != "/api/triage":
            return self._json({"error": "not found"}, 404)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "invalid json"}, 400)
        if req.get("id") and req["id"] != "custom":
            email = next((e for e in EMAILS if e["id"] == req["id"]), None)
            if email is None:
                return self._json({"error": "unknown id"}, 404)
        else:
            email = {"id": "custom", "from_name": req.get("from_name", ""), "from_email": "",
                     "brand": req.get("brand", ""), "subject": req.get("subject", ""), "body": req.get("body", "")}
        if not (email.get("body") or "").strip():
            return self._json({"error": "Paste the email body first."}, 400)
        if email["id"] in CACHE:
            return self._json(CACHE[email["id"]])
        INTERACTIVE.clear()  # pause the background inbox so this email goes first
        try:
            result = triage(email, PROFILE, backend=BACKEND)
        finally:
            INTERACTIVE.set()
        if email["id"] != "custom" and not result.get("warnings"):
            with LOCK:
                CACHE[email["id"]] = result
                _save_cache()
        return self._json(result)


def main():
    global BACKEND
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--backend", default="auto", choices=["auto", "rules", "adaption", "openai", "claude"])
    ap.add_argument("--workers", type=int, default=2, help="emails processed in parallel on start")
    ap.add_argument("--fresh", action="store_true", help="ignore the saved triage cache")
    args = ap.parse_args()
    BACKEND = args.backend
    global CACHE_FILE
    engine = backend_name(BACKEND)
    if not engine.startswith("rules"):
        slug = re.sub(r"[^a-z0-9]+", "-", engine.lower()).strip("-")
        CACHE_FILE = Path(__file__).resolve().parent / ".cache" / f"triage-{slug}.json"
        if CACHE_FILE.exists() and not args.fresh:
            CACHE.update(json.loads(CACHE_FILE.read_text()))
            print(f"[inbox] loaded {len(CACHE)} cached results from {CACHE_FILE.name}")
        warm_up(args.workers)
    print(f"Inbox demo on http://localhost:{args.port}  engine: {backend_name(BACKEND)}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
