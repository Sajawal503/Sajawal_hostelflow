"""Configuration for Sajawal HostelFlow.

Reads settings from environment variables and an optional .env file.
No secret is ever hard-coded. The AI assistant is read-only and works
without any external API key; an optional key can be configured for a
future LLM-backed mode.
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_dotenv(path=None):
    """Load KEY=VALUE pairs from a .env file into os.environ (no overwrite)."""
    p = path or os.path.join(BASE_DIR, ".env")
    if not os.path.exists(p):
        return
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()

APP_NAME = "Sajawal HostelFlow"
DEVELOPER_NAME = "Sajawal"
DEVELOPER_EMAIL = "sajjokhan503@gmail.com"
CURRENCY = "PKR"

# Database file (SQLite). Override with HOSTELFLOW_DB env var.
DB_PATH = os.environ.get("HOSTELFLOW_DB", os.path.join(BASE_DIR, "hostelflow.db"))

# Optional external AI API key (never required; assistant works without it).
AI_API_KEY = os.environ.get("HOSTELFLOW_AI_API_KEY", "")
AI_API_URL = os.environ.get("HOSTELFLOW_AI_API_URL", "")

# Default expense categories (seeded on first init).
DEFAULT_CATEGORIES = [
    "Groceries",
    "Utilities",
    "Maintenance",
    "Rent",
    "Cook / Staff",
    "Transport",
    "Other",
]
