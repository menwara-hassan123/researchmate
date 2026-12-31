"""All settings in one place. Secrets come from .env and are never printed or logged."""
import os
from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("MODEL", "gpt-4.1-mini")

# Guardrail limits for the research question
MIN_QUESTION_CHARS = 10
MAX_QUESTION_CHARS = 500

# Email (optional). If any of these is empty, the email agent only shows a preview.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")

# Where sessions and logs are stored
SESSION_DB = "researchmate_sessions.db"
LOG_DIR = "logs"