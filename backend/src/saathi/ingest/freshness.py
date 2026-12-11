"""Outdated-content detection from the dates a page states about itself.

A page can be unchanged for months and still be correct, and a page fetched today can still carry
an offer that ended last year. So besides "not changed for N days" (admin status), each page's
text is scanned for:

- expired:  "valid till / until / up to / offer ends / last date <date>" where the date has passed
- old:      "last updated / as on / effective (from) / w.e.f. <date>" older than stale_after_days
- old_fy:   "FY 2023-24" / "financial year 2023-24" once that financial year (April-March) ended
            more than a year ago

Dates are read in Indian order (day before month) when written with numbers.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS |= {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS["sept"] = 9
MONTHS |= {"जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7,
           "अगस्त": 8, "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12,
           "दिसम्बर": 12}
MONTH_RX = "|".join(sorted(MONTHS, key=len, reverse=True))

DATE_RX = re.compile(
    rf"(?P<dmy>(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m1>{MONTH_RX})\.?,?\s+(?P<y1>\d{{4}}))"
    rf"|(?P<mdy>(?P<m2>{MONTH_RX})\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>\d{{4}}))"
    rf"|(?P<num>(?P<d3>\d{{1,2}})[/.-](?P<m3>\d{{1,2}})[/.-](?P<y3>\d{{4}}))"
    rf"|(?P<iso>(?P<y4>\d{{4}})-(?P<m4>\d{{2}})-(?P<d4>\d{{2}}))"
    rf"|(?P<my>(?P<m5>{MONTH_RX})\.?,?\s+(?P<y5>\d{{4}}))",
    re.I,
)
EXPIRY_RX = re.compile(
    r"\b(valid\s+(?:till|until|upto|up\s+to|through)|offer\s+(?:valid\s+)?(?:till|until|ends?|closes?)|"
    r"(?:ends?|expires?|closes?)\s+on|last\s+date(?:\s+(?:is|to\s+apply|for\s+\w+))?|till|until|upto|up\s+to|"
    r"on\s+or\s+before)\s*:?\s*$",
    re.I,
)
AS_OF_RX = re.compile(
    r"\b(last\s+(?:updated|revised|modified)(?:\s+on)?|updated\s+on|as\s+on|as\s+of|effective(?:\s+from)?|"
    r"w\.?\s?e\.?\s?f\.?|with\s+effect\s+from|revised\s+on)\s*:?\s*$",
    re.I,
)
FY_RX = re.compile(r"\b(?:FY|F\.Y\.|financial\s+year|वित्त\s+वर्ष)\s*:?\s*(20\d\d)\s*[-–/]\s*(\d{2}|20\d\d)\b", re.I)


@dataclass(frozen=True)
class StaleFlag:
    url: str
    kind: str          # expired | old | old_fy
    when: date         # the date found (for old_fy: the end of that financial year)
    evidence: str      # the sentence it came from


def _to_date(m: re.Match) -> date | None:
    g = m.groupdict()
    try:
        if g["dmy"]:
            return date(int(g["y1"]), MONTHS[g["m1"].lower()], int(g["d1"]))
        if g["mdy"]:
            return date(int(g["y2"]), MONTHS[g["m2"].lower()], int(g["d2"]))
        if g["num"]:
            return date(int(g["y3"]), int(g["m3"]), int(g["d3"]))  # Indian order: dd/mm/yyyy
        if g["iso"]:
            return date(int(g["y4"]), int(g["m4"]), int(g["d4"]))
        if g["my"]:  # "March 2024": the end of the month, so nothing is flagged early
            y, mth = int(g["y5"]), MONTHS[g["m5"].lower()]
            return date(y, mth, calendar.monthrange(y, mth)[1])
    except ValueError:  # 31/02/2024 and similar
        return None
    return None


def _sentences(text: str) -> list[str]:
    out = []
    for line in text.split("\n"):
        out.extend(s.strip() for s in re.split(r"(?<=[.!?।])\s+(?=[A-Zऀ-ॿ])", line) if s.strip())
    return out


def scan_page(url: str, text: str, today: date, stale_after_days: int = 365) -> list[StaleFlag]:
    flags: list[StaleFlag] = []
    seen: set[tuple[str, date]] = set()

    def add(kind: str, when: date, sentence: str) -> None:
        if (kind, when) not in seen:
            seen.add((kind, when))
            flags.append(StaleFlag(url, kind, when, sentence[:300]))

    for sentence in _sentences(text):
        for m in DATE_RX.finditer(sentence):
            d = _to_date(m)
            if d is None:
                continue
            before = sentence[max(0, m.start() - 60):m.start()]
            after = sentence[m.end():m.end() + 12]
            if (EXPIRY_RX.search(before) or re.match(r"\s*तक", after)) and d < today:
                add("expired", d, sentence)
            elif AS_OF_RX.search(before) and d < today - timedelta(days=stale_after_days):
                add("old", d, sentence)
        for m in FY_RX.finditer(sentence):
            start = int(m.group(1))
            fy_end = date(start + 1, 3, 31)
            if fy_end < today - timedelta(days=365):  # the year before last, or older
                add("old_fy", fy_end, sentence)
    return flags


def expired_in(text: str, today: date) -> list[StaleFlag]:
    """Expired statements inside a piece of text (used to warn on an answer that quotes one)."""
    return [f for f in scan_page("", text, today, stale_after_days=10**6) if f.kind == "expired"]
