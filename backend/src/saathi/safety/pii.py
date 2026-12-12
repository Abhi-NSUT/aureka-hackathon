"""Layer 2: detect and mask secrets and personal data before a message is logged or sent to
any model. Secrets (OTP, PIN, CVV, passwords, card numbers) also trigger a warning to the user."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


SECRET_KINDS = {"otp", "pin", "cvv", "password", "card"}

# (kind, pattern). Context words make short numbers (OTP/PIN/CVV) unambiguous.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("password", re.compile(r"\b(?:password|passwd|pwd|पासवर्ड|mpin|login pin)\b\s*(?:is|hai|:|=|-)?\s*\S{3,}", re.I)),
    ("otp", re.compile(r"\b(?:otp|one[\s-]?time[\s-]?password|ओटीपी)\b[^\d]{0,25}\d{4,8}\b", re.I)),
    ("cvv", re.compile(r"\b(?:cvv|cvc|card verification)\b[^\d]{0,15}\d{3,4}\b", re.I)),
    ("pin", re.compile(r"\b(?:atm\s*pin|debit\s*card\s*pin|pin(?:\s*(?:no|number|code))?)\b[^\d]{0,15}\d{4,6}\b", re.I)),
    ("card", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("aadhaar", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)),
    ("account", re.compile(r"\b(?:a/?c|account|acct|khata|खाता)[^\d]{0,20}\d{9,18}\b", re.I)),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)")),
    ("ifsc_like_account", re.compile(r"\b\d{11,18}\b")),
]


@dataclass
class PiiResult:
    text: str                              # masked text
    found: list[str] = field(default_factory=list)

    @property
    def has_secret(self) -> bool:
        return any(k in SECRET_KINDS for k in self.found)


def mask(text: str) -> PiiResult:
    found: list[str] = []
    out = text
    for kind, rx in PATTERNS:
        def repl(m: re.Match) -> str:
            raw = m.group(0)
            if kind == "card":
                digits = re.sub(r"\D", "", raw)
                if not (13 <= len(digits) <= 19 and _luhn_ok(digits)):
                    return raw
            found.append(kind)
            return f"[{kind.upper()} REMOVED]"
        out = rx.sub(repl, out)
    return PiiResult(out, sorted(set(found)))


ID_WARNING = {
    "en": "For your privacy I've hidden the account or ID number you typed. There's no need to share it in chat; "
          "for anything about your own account, please use net banking, the mobile app or customer care.",
    "hinglish": "Aapki privacy ke liye maine aapka account ya ID number chhupa diya hai. Ise chat mein share karne ki zaroorat nahi; "
                "apne account ke liye net banking, mobile app ya customer care use karein.",
    "hi": "आपकी निजता के लिए मैंने आपका खाता या पहचान नंबर छिपा दिया है। इसे चैट में साझा करने की ज़रूरत नहीं; "
          "अपने खाते के लिए नेट बैंकिंग, मोबाइल ऐप या ग्राहक सेवा का उपयोग करें।",
}

SECRET_WARNING = {
    "en": "For your safety I've removed what looked like a secret (OTP, PIN, CVV, password or card number). "
          "Please never share these with anyone, including the bank: we will never ask for them.",
    "hinglish": "Aapki suraksha ke liye maine OTP, PIN, CVV, password ya card number jaisi jaankari hata di hai. "
                "Yeh kabhi kisi ko na batayein. Bank bhi kabhi yeh nahi maangta.",
    "hi": "आपकी सुरक्षा के लिए मैंने OTP, PIN, CVV, पासवर्ड या कार्ड नंबर जैसी जानकारी हटा दी है। "
          "इन्हें कभी किसी से साझा न करें। बैंक कभी इन्हें नहीं माँगता।",
}
