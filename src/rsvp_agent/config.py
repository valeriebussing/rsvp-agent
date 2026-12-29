"""Environment configuration; no credentials loaded at import time."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    mode: str
    backend: str
    event_path: Path
    prompt_path: Path
    state_path: Path
    public_url: str
    account_sid: str
    auth_token: str
    sender: str
    openai_key: str
    model: str
    database_url: str
    proactive: bool
    reminder_sid: str

    @classmethod
    def load(cls):
        load_dotenv()
        e = os.environ
        mode = e.get("APP_MODE", "demo")
        backend = e.get("PERSISTENCE_BACKEND", "google_sheets")
        if mode not in {"demo", "prod"} or backend not in {"google_sheets", "postgres"}:
            raise ValueError("Invalid application mode or persistence backend")
        if mode == "prod" and backend != "postgres":
            raise ValueError("Production requires PostgreSQL")
        url = e["PUBLIC_BASE_URL"].rstrip("/")
        if not url.startswith("https://"):
            raise ValueError("PUBLIC_BASE_URL must use HTTPS")
        return cls(
            mode,
            backend,
            Path(e.get("EVENT_CONFIG_PATH", "event_config.json")),
            Path(e.get("SYSTEM_PROMPT_PATH", "prompt/LLM_prompt.md")),
            Path(e.get("STATE_PATH", "data/message_processing.sqlite3")),
            url,
            e["TWILIO_ACCOUNT_SID"],
            e["TWILIO_AUTH_TOKEN"],
            e["TWILIO_WHATSAPP_FROM"],
            e["OPENAI_API_KEY"],
            e.get("OPENAI_MODEL", "gpt-4.1-mini"),
            e.get("DATABASE_URL", ""),
            e.get("WHATSAPP_PROACTIVE_MESSAGES_ENABLED", "false").lower() == "true",
            e.get("TWILIO_RSVP_REMINDER_CONTENT_SID", ""),
        )
