"""Create the local .env file for FindIt without pasting secrets into chat or code.

Usage (Windows, from the findit folder):
    $env:GEMINI_API_KEY="your-key"
    .\\venv\\Scripts\\python.exe scripts\\make_env.py D:\\secret.json you@example.com
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

# Public Firebase web config (safe to share: it identifies the project, it is not a secret).
PUBLIC_CONFIG = {
    "FIREBASE_API_KEY": "AIzaSyBCJnuLNRIu2o-KurU49F5BZj85tHXZQOc",
    "FIREBASE_AUTH_DOMAIN": "findit-1208.firebaseapp.com",
    "FIREBASE_PROJECT_ID": "findit-1208",
    "FIREBASE_STORAGE_BUCKET": "findit-1208.firebasestorage.app",
    "FIREBASE_MESSAGING_SENDER_ID": "141971191978",
    "FIREBASE_APP_ID": "1:141971191978:web:552c0c9fbf6ca91b4af8d3",
}


def load_service_account(path: Path) -> str:
    """Read the key file and return it as one line of compact JSON."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.exit(f"Could not read a JSON key from {path}: {exc}")
    if data.get("type") != "service_account" or "private_key" not in data:
        sys.exit("That file is not a Firebase service account key.")
    if data.get("project_id") != PUBLIC_CONFIG["FIREBASE_PROJECT_ID"]:
        print(f"Warning: key is for project '{data.get('project_id')}', not findit-1208.")
    return json.dumps(data, separators=(",", ":"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Write FindIt's local .env file.")
    parser.add_argument("key_file", type=Path, help="Path to the Firebase service account .json file")
    parser.add_argument("admin_emails", nargs="?", default="", help="Admin email(s), comma-separated")
    args = parser.parse_args()

    service_account = load_service_account(args.key_file)

    if ENV_PATH.exists():
        if input(f"{ENV_PATH} already exists. Overwrite? (y/N): ").strip().lower() != "y":
            sys.exit("Cancelled. Nothing was changed.")

    # Prefer the GEMINI_API_KEY environment variable (hidden paste fails in some Windows terminals).
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        gemini_key = getpass.getpass("Paste your Gemini API key (hidden, then Enter): ").strip()
    if not gemini_key:
        gemini_key = input("Hidden paste was empty. Paste the Gemini API key here (visible): ").strip()
    if not gemini_key:
        sys.exit("Gemini API key is required.")
    admin_emails = (args.admin_emails or input("Admin email(s), comma-separated: ")).strip().lower()
    if "@" not in admin_emails:
        sys.exit("Please enter at least one email address.")

    lines = [
        f"GEMINI_API_KEY={gemini_key}",
        # Single quotes keep the JSON (and its \n escapes) exactly as-is for python-dotenv.
        f"FIREBASE_SERVICE_ACCOUNT_JSON='{service_account}'",
        f"ADMIN_EMAILS={admin_emails}",
        *(f"{name}={value}" for name, value in PUBLIC_CONFIG.items()),
        "GOOGLE_MAPS_API_KEY=",
        "APP_ENV=development",
        "MAX_UPLOAD_MB=5",
        "RATE_LIMIT_PER_MINUTE=60",
    ]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Done. Wrote {ENV_PATH} (it is in .gitignore and will not be committed).")


if __name__ == "__main__":
    main()
