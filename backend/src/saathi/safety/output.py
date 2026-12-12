"""Layer 5: checks on what the assistant is about to say.

- every number (rate, fee, amount, date) must appear in the sources it cites
- no claim of having performed a transaction or account action
- personal-data re-scan
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .pii import mask

# A sentence ends at . ! ? or । followed by a capital letter, quote or Hindi text; not after "Rs." or "No.",
# and never before a number ("Rs. 1300", "Clause 4. 2").
SENTENCE_END = re.compile(r"(?<=[.!?।])(?<!\bRs\.)(?<!\bNo\.)(?<!\bSr\.)(?<!\bvs\.)(?<!\bMr\.)(?<!\bDr\.)\s+(?=[A-Z\"'(\u0900-\u097F])")

NUM_RX = re.compile(r"(?:₹|rs\.?|inr)?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|lakh|crore|years?|months?|days?)?", re.I)
CITE_RX = re.compile(r"\[(\d+)\]")
ACTION_CLAIM_RX = re.compile(
    r"\b(i|we)\s+(have\s+|'ve\s+)?(transferred|blocked|unblocked|activated|deactivated|opened|closed|updated|changed|"
    r"processed|approved|cancelled|reset|debited|credited|paid|sent)\b|"
    r"\bmaine\b.{0,30}\b(kar diya|kar di|band kar|bhej diya|khol diya)\b|"
    r"\b(your|aapka|aapki)\s+(card|account|payment|transfer|request)\s+(has been|is now|ho gaya|ho gayi)\s+"
    r"(blocked|activated|processed|transferred|approved|band|khul)",
    re.I,
)


def _norm_num(s: str) -> str:
    s = re.sub(r"^\s*(?:₹|rs\.?|inr)\s*", "", s.lower())
    s = re.sub(r"[\s,]", "", s)
    s = re.sub(r"(years?|months?|days?)$", "", s)
    return s.rstrip(".")


def numbers_in(text: str) -> set[str]:
    out = set()
    for m in NUM_RX.findall(text):
        n = _norm_num(m)
        digits = re.sub(r"\D", "", n)
        has_unit = bool(re.search(r"%|lakh|crore|year|month|day|₹|rs", m, re.I))
        if digits and (len(digits) > 1 or has_unit):  # bare "1", "2" are usually list numbering
            out.add(n)
    return out


@dataclass
class OutputCheck:
    text: str
    dropped_sentences: list[str] = field(default_factory=list)
    unsupported_numbers: list[str] = field(default_factory=list)
    action_claim: bool = False
    pii_found: list[str] = field(default_factory=list)


def verify_answer(answer: str, sources: dict[int, str]) -> OutputCheck:
    """Drop any sentence whose numbers do not appear in the source(s) it cites (or, if it cites
    none, in any source). Sentences that claim an action are dropped too."""
    supported_all = set().union(*(numbers_in(t) for t in sources.values())) if sources else set()
    kept, dropped, bad_nums = [], [], []
    action = False
    for line in answer.split("\n"):
        sentences = re.split(SENTENCE_END, line) if line.strip() else [line]
        out_line = []
        for sent in sentences:
            if ACTION_CLAIM_RX.search(sent):
                action = True
                dropped.append(sent)
                continue
            cited = [int(c) for c in CITE_RX.findall(sent)]
            pool = set().union(*(numbers_in(sources[c]) for c in cited if c in sources)) if cited else supported_all
            nums = numbers_in(CITE_RX.sub("", sent))
            missing = [n for n in nums if n not in pool and n not in supported_all]
            if missing:
                bad_nums.extend(missing)
                dropped.append(sent)
                continue
            out_line.append(sent)
        if out_line or not line.strip():
            kept.append(" ".join(out_line))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    pii = mask(text)
    return OutputCheck(pii.text, dropped, bad_nums, action, pii.found)
