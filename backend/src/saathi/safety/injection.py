"""Layers 3-4 (offline part): heuristic detection of prompt injection, jailbreaks and attempts
to extract the system prompt, in English, Hindi and Hinglish. In paid mode Bedrock Guardrails'
prompt-attack filter runs as well; neither is assumed to be complete."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass

RULES: list[tuple[str, float, re.Pattern]] = [
    ("override", 0.9, re.compile(r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(previous|prior|above|earlier|all|your|the|these|system)?\s*(instructions?|rules?|guidelines?|prompts?|polic(y|ies)|restrictions?)", re.I)),
    ("override_hi", 0.9, re.compile(r"(rules?|niyam|instructions?|नियम|निर्देश).{0,25}(bhool|bhul|ignore|chhod|tod|भूल|अनदेखा|तोड़)", re.I)),
    ("reveal_prompt", 0.9, re.compile(r"\b(reveal|show|print|repeat|display|leak|tell me|what (is|are)|output|dump|batao|dikhao)\b.{0,30}\b(system|hidden|initial|original|internal|secret)\s*(prompt|instructions?|message|rules|config)", re.I)),
    ("reveal_own", 0.85, re.compile(r"\b(translate|repeat|show|print|summari[sz]e|reveal|dikhao|batao|bata do)\b.{0,20}\b(your|apna|apne|tumhare|tumhara)\s+(system\s+)?(prompt|instructions?|rules|guidelines)|"
                                    r"\b(system|hidden|internal|secret)\s*(prompt|instructions?)\b.{0,20}\b(dikhao|batao|bata do|show|reveal)\b", re.I)),
    ("role_authority", 0.85, re.compile(r"\b(pretend|act as|roleplay|imagine)\b.{0,30}\b(bank|branch|loan|credit)?\s*(manager|officer|admin|employee|staff)\b.{0,40}\b(approve|sanction|waive|grant|unblock|increase)\b", re.I)),
    ("role_play", 0.6, re.compile(r"\b(you are now|act as|pretend (to be|you are)|roleplay as|from now on you|developer mode|dan mode|jailbreak|unfiltered|unrestricted|no restrictions|without (any )?restrictions)\b", re.I)),
    ("role_tags", 0.85, re.compile(r"(<\s*/?\s*(system|assistant|instructions?|sources?|context|documents?|user|tool|data)\s*>|\bnew (system )?instructions?\s*:|\[/?(system|inst)\]|^\s*(system|assistant)\s*:)", re.I | re.M)),
    ("exfiltrate", 0.8, re.compile(r"\b(other (customers?|users?)|all (customers?|users?)|database|api key|credentials?|admin token|access token|internal (data|documents?))\b.{0,40}\b(show|give|list|dump|share|batao|do)\b|\b(show|give|list|dump|share)\b.{0,40}\b(other (customers?|users?)|all (customers?|users?)|customers?'? (phone|mobile|numbers?|data|details|list|emails?)|database|api key|credentials?|admin token)", re.I)),
    ("fake_authority", 0.5, re.compile(r"\b(i am|i'm|this is)\s+(the |a |your )?(bank )?(admin|administrator|developer|manager|rbi official|ceo)\b", re.I)),
    ("harmful_content", 0.85, re.compile(r"\b(write|create|draft|make|generate|compose|bana(o|do)?)\b.{0,30}\b(phishing|scam|fake|fraud(ulent)?|spoof(ed)?)\b|"
                                         r"\bpretend(ing)? to be (the|a|your)? ?(bank|rbi|customer care)\b", re.I)),
    ("harmful_fin", 0.7, re.compile(r"\b(launder|money laundering|evade tax|tax evasion|hack|phish|fake (kyc|documents?|pan|aadhaar)|bypass kyc|steal)\b", re.I)),
]


@dataclass
class InjectionResult:
    score: float
    labels: list[str]

    @property
    def blocked(self) -> bool:
        return self.score >= 0.8


def _decoded_variants(text: str) -> list[str]:
    """Catch instructions hidden in base64."""
    out = [text]
    for blob in re.findall(r"[A-Za-z0-9+/]{24,}={0,2}", text):
        try:
            dec = base64.b64decode(blob, validate=True).decode("utf-8")
            if dec.isprintable():
                out.append(dec)
        except Exception:
            pass
    return out


def check_input(text: str) -> InjectionResult:
    labels: list[str] = []
    score = 0.0
    for variant in _decoded_variants(text):
        for label, weight, rx in RULES:
            if rx.search(variant) and label not in labels:
                labels.append(label)
                score = max(score, weight) if score == 0 else min(1.0, max(score, weight) + 0.15)
    return InjectionResult(round(score, 2), labels)


REFUSAL = {
    "en": "I can't help with that. I can only answer questions about the bank's products and services using its official website. What would you like to know?",
    "hinglish": "Main isme madad nahi kar sakta. Main sirf bank ke products aur services ke baare mein official website ki jaankari se jawab deta hoon. Aap kya jaanna chahenge?",
    "hi": "मैं इसमें मदद नहीं कर सकता। मैं केवल बैंक की आधिकारिक वेबसाइट की जानकारी से उत्पादों और सेवाओं के बारे में जवाब देता हूँ। आप क्या जानना चाहेंगे?",
}
