"""Optional second input check by OpenAI's moderation model (free with an OpenAI key).

The local injection and PII checks always run first; this adds harm categories they do not cover
(harassment, hate, violence, self-harm, sexual content). If the call fails or is slow, the message
is not blocked: the local checks have already passed, and a moderation outage must not stop the chat.
"""
from __future__ import annotations

import logging

import httpx

from ..config import Settings

log = logging.getLogger(__name__)

# A self-harm message gets a caring reply with a helpline instead of a plain refusal.
SELF_HARM = {"self-harm", "self-harm/intent", "self-harm/instructions"}


class Moderator:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        key = settings.openai_key()
        if not key:
            raise RuntimeError("SAATHI_MODERATION_PROVIDER=openai needs SAATHI_OPENAI_API_KEY (or OPENAI_API_KEY).")
        self.model = settings.openai_moderation_model
        self.client = httpx.Client(base_url=settings.openai_base_url.rstrip("/") + "/",
                                   headers={"Authorization": f"Bearer {key}"}, timeout=2.0, transport=transport)

    def check(self, text: str) -> set[str]:
        """Flagged categories ('' set = fine, or the check could not run)."""
        try:
            r = self.client.post("moderations", json={"model": self.model, "input": text[:4000]})
            r.raise_for_status()
            res = r.json()["results"][0]
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
            log.warning("moderation check skipped: %s", e)
            return set()
        if not res.get("flagged"):
            return set()
        return {k for k, v in (res.get("categories") or {}).items() if v}


def make_moderator(settings: Settings) -> Moderator | None:
    return Moderator(settings) if settings.moderation_provider == "openai" else None
