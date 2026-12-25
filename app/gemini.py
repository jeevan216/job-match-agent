"""Creates the real Gemini client. Tests never use this file."""
import os

from dotenv import load_dotenv
from google import genai

TIMEOUT_MS = 90_000


def read_key():
    """Read .env each time, so a new key works without a restart."""
    load_dotenv(override=True)
    return os.getenv("GEMINI_API_KEY", "").strip()


def make_client():
    """Return a client, or None when there is no key in .env."""
    key = read_key()
    if not key:
        return None
    return genai.Client(api_key=key, http_options={"timeout": TIMEOUT_MS})
