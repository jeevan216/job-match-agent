"""Creates the real Gemini client. Tests never use this file."""
import os

from dotenv import load_dotenv
from google import genai

TIMEOUT_MS = 90_000


def make_client():
    """Return a client, or None when there is no key in .env."""
    load_dotenv()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    return genai.Client(api_key=key, http_options={"timeout": TIMEOUT_MS})
