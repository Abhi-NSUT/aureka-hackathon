"""Light-weight fact extraction (product + attribute + qualifiers -> value) used to spot the
same fact stated differently on two pages, e.g. an FD rate on the rates page vs the FAQ."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

PRODUCTS = [
    "senior citizen fixed deposit", "tax saver fixed deposit", "fixed deposit", "recurring deposit",
    "basic savings account", "savings account", "current account", "salary account", "credit card", "debit card", "home loan",
    "car loan", "personal loan", "gold loan", "business loan", "locker",
]
ATTRIBUTES = [
    "interest rate", "minimum balance", "average monthly balance", "annual fee", "joining fee", "renewal fee",
    "processing fee", "late payment fee", "cash withdrawal fee", "foreign currency markup", "prepayment charges",
    "locker rent", "minimum deposit", "maximum tenure", "minimum tenure", "rate",
]
QUALIFIER_RX = re.compile(
    r"(\d+\s*(?:years?|yrs?|months?|days?)(?:\s*(?:to|-|–)\s*\d+\s*(?:years?|yrs?|months?|days?))?|senior citizens?|general|metro|urban|rural|semi-urban)",
    re.I,
)
VALUE_RX = re.compile(r"(?:₹|rs\.?|inr)\s?[\d,]+(?:\.\d+)?|\d+(?:\.\d+)?\s?%", re.I)


@dataclass(frozen=True)
class Fact:
    url: str
    subject: str
    attribute: str
    value: str
    evidence: str


def _norm_value(v: str) -> str:
    v = v.lower().replace("rs.", "₹").replace("rs", "₹").replace("inr", "₹").replace(",", "").replace(" ", "")
    return v


def _norm_qual(q: str) -> str:
    q = q.lower()
    q = re.sub(r"\byrs?\b", "years", q)
    q = re.sub(r"\byear\b", "years", q)
    q = re.sub(r"\bmonth\b", "months", q)
    q = re.sub(r"\bcitizens\b", "citizen", q)
    return re.sub(r"\s+", " ", q).strip()


def extract_facts(url: str, title: str, text: str) -> list[Fact]:
    facts: list[Fact] = []
    page_product = next((p for p in PRODUCTS if p in title.lower()), "")
    for line in text.split("\n"):
        cells = [c.split(":", 1) for c in line.split(" | ")]
        if len(cells) > 1 and all(len(c) == 2 for c in cells):
            # table row "Header: value | Header: value": one fact per value cell
            row_quals = {_norm_qual(q) for h, v in cells if not VALUE_RX.search(v) for q in QUALIFIER_RX.findall(f"{h} {v}")}
            row_product = next((p for h, v in cells for p in PRODUCTS if p in v.lower()), page_product)
            for h, v in cells:
                vals = VALUE_RX.findall(v)
                attr = next((a for a in ATTRIBUTES if a in h.lower()), None)
                if not vals or not attr or not row_product:
                    continue
                quals = sorted(row_quals | {_norm_qual(q) for q in QUALIFIER_RX.findall(h)})
                subject = row_product + (" [" + ", ".join(quals) + "]" if quals else "")
                facts.append(Fact(url, subject, attr, _norm_value(vals[0]), line.strip()[:300]))
            continue
        facts.extend(_sentence_facts(url, line, page_product))
    return facts


def _sentence_facts(url: str, text: str, page_product: str) -> list[Fact]:
    facts: list[Fact] = []
    for line in re.split(r"(?<=[.!?])\s+", text):
        low = re.sub(r"\bfds?\b", "fixed deposit", line.lower())
        values = VALUE_RX.findall(line)
        if not values:
            continue
        attr = next((a for a in ATTRIBUTES if a in low), None)
        if not attr:
            continue
        product = next((p for p in PRODUCTS if p in low), page_product)
        if not product:
            continue
        quals = sorted({_norm_qual(q) for q in QUALIFIER_RX.findall(line)})
        subject = product + (" [" + ", ".join(quals) + "]" if quals else "")
        facts.append(Fact(url, subject, attr, _norm_value(values[0]), line.strip()[:300]))
    return facts


def find_conflicts(facts: list[Fact]) -> list[dict]:
    """Same (subject, attribute) with different values on different pages."""
    groups: dict[tuple[str, str], dict[str, list[Fact]]] = defaultdict(lambda: defaultdict(list))
    for f in facts:
        groups[(f.subject, f.attribute)][f.value].append(f)
    conflicts = []
    for (subject, attribute), by_value in groups.items():
        urls = {f.url for fs in by_value.values() for f in fs}
        if len(by_value) > 1 and len(urls) > 1:
            conflicts.append({
                "subject": subject,
                "attribute": attribute,
                "values": [
                    {"value": v, "urls": sorted({f.url for f in fs}), "evidence": fs[0].evidence}
                    for v, fs in by_value.items()
                ],
            })
    return conflicts
