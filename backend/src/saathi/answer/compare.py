"""Comparison tables and clarifying questions.

Everything here is built from page text, never by a model, so every value in a table is quoted
from the website and carries its source:

- rows_to_table: turns table rows quoted in an answer ("Feature: Annual fee | Everyday Card: ₹499 |
  ...") into a real table.
- compare_pages: "savings account vs fixed deposit": looks each product up separately, pulls its
  rates, balances and fees from its own page, and lines them up side by side.
- catalog / clarify_*: the product types the site actually has, used to offer tappable options
  when a question is too vague to answer well.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..ingest.facts import ATTRIBUTES, PRODUCTS, extract_facts

CITE_RX = re.compile(r"\s*\[(\d+)\]")
DEVANAGARI_RX = re.compile(r"[ऀ-ॿ]")

COMPARE_WORDS_RX = re.compile(
    r"\b(compare|comparison|difference|differences|differ|between|better|which is|what is|"
    r"tulna|antar|farak|fark|karo|kijiye|batao|bataiye|bataye|kya|hai|mein|me|main|the|a|an|please|plz|"
    r"of|in|my|me|for)\b|[?।]|(तुलना|अंतर|में|क्या|है)",
    re.I,
)
SPLIT_RX = re.compile(r"\s*(?:\bvs\.?\b|\bversus\b|\band\b|\bor\b|\baur\b|\bya\b|\bwith\b|\bcompared to\b|"
                      r"\bagainst\b|,|/|&|और|या)\s*", re.I)

# Product words customers use -> the product names the fact extractor knows.
PRODUCT_SYNONYMS = {
    r"\bfds?\b|fixed deposit|सावधि जमा|एफडी": "fixed deposit",
    r"\brds?\b|recurring deposit": "recurring deposit",
    r"basic savings|zero balance|\bbsbda\b|जीरो बैलेंस": "basic savings account",
    r"(?<!basic )savings?( account)?|bachat|बचत": "savings account",
    r"current account": "current account",
    r"salary account": "salary account",
    r"credit cards?": "credit card",
    r"debit cards?": "debit card",
    r"home loan|housing loan|ghar ke liye loan|होम लोन": "home loan",
    r"car loan|vehicle loan": "car loan",
    r"personal loan": "personal loan",
    r"gold loan": "gold loan",
    r"business loan": "business loan",
    r"locker": "locker",
}
ATTRIBUTE_SYNONYMS = {
    r"interest|byaa?j|biyaj|rates?\b|ब्याज|दर": "interest rate",
    r"minimum balance|min balance|average monthly balance|\bamb\b|kam se kam balance": "average monthly balance",
    r"annual fee|yearly fee": "annual fee",
    r"joining fee": "joining fee",
    r"processing fee": "processing fee",
    r"charges?|fees?|shulk|शुल्क": "charges",
}
# attributes too vague to show as a comparison row
SKIP_ATTRS = {"rate"}


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    cites: list[int]          # citation per row (same-page table) or per column (comparison), see `cite_by`
    cite_by: str = "row"      # "row" | "column"
    caption: str = ""

    def to_dict(self) -> dict:
        return {"columns": self.columns, "rows": self.rows, "cites": self.cites, "cite_by": self.cite_by,
                "caption": self.caption}


# ---------------------------------------------------------------------- same-page tables
def _row_cells(line: str) -> tuple[list[tuple[str, str]], int | None] | None:
    line = re.sub(r"^\s*[-•]\s+", "", line.strip())
    cite = CITE_RX.search(line)
    n = int(cite.group(1)) if cite else None
    line = CITE_RX.sub("", line).strip()
    if " | " not in line:
        return None
    cells = [c.split(":", 1) for c in line.split(" | ")]
    if not all(len(c) == 2 for c in cells):
        return None
    return [(h.strip(), v.strip()) for h, v in cells], n


def rows_to_table(body: str) -> Table | None:
    """Find the largest run of table rows (same headers) quoted in an answer and return it as a table."""
    groups: list[tuple[list[str], list[list[str]], list[int]]] = []
    for line in body.split("\n"):
        parsed = _row_cells(line)
        if not parsed:
            continue
        cells, n = parsed
        headers = [h for h, _ in cells]
        if groups and groups[-1][0] == headers:
            groups[-1][1].append([v for _, v in cells])
            groups[-1][2].append(n or 0)
        else:
            groups.append((headers, [[v for _, v in cells]], [n or 0]))
    groups = [g for g in groups if len(g[1]) >= 2]
    if not groups:
        return None
    headers, rows, cites = max(groups, key=lambda g: len(g[1]))
    return Table(headers, rows, cites, "row")


# ---------------------------------------------------------------------- product detection
def products_in(text: str) -> list[str]:
    low = text.lower()
    found = []
    for rx, name in PRODUCT_SYNONYMS.items():
        m = re.search(rx, low)
        if m and name not in found:
            found.append((m.start(), name))
    return [n for _, n in sorted(found)]


def attribute_in(text: str) -> str | None:
    low = text.lower()
    for rx, name in ATTRIBUTE_SYNONYMS.items():
        if re.search(rx, low):
            return name
    return None


def compare_targets(question: str) -> list[str]:
    """'Compare savings account and FD' -> ['savings account', 'fixed deposit']. Known product
    names are used when two or more are named; otherwise the question is split on 'vs', 'and', ..."""
    known = products_in(question)
    if len(known) >= 2:
        return known[:3]
    stripped = COMPARE_WORDS_RX.sub(" ", question)
    parts = [re.sub(r"\s+", " ", p).strip(" .-") for p in SPLIT_RX.split(stripped)]
    return [p for p in parts if re.search(r"\w{2,}", p)][:3]


# ---------------------------------------------------------------------- cross-page comparison
def _num(v: str) -> float:
    try:
        return float(re.sub(r"[^\d.]", "", v) or "nan")
    except ValueError:
        return float("nan")


def _show_value(v: str) -> str:
    """Facts store '₹10000' / '7.25%': show the rupee amount with Indian digit grouping."""
    if v.startswith("₹"):
        digits = v[1:]
        whole, _, frac = digits.partition(".")
        if len(whole) > 3:
            head, tail = whole[:-3], whole[-3:]
            head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
            whole = f"{head},{tail}"
        return "₹" + whole + (f".{frac}" if frac else "")
    return v


def _cell(values: list[tuple[str, str]], lang: str) -> str:
    """values: (value, qualifiers). One value -> 'value (qualifier)'; several -> a range."""
    uniq = list(dict.fromkeys(values))
    if len(uniq) == 1:
        v, q = uniq[0]
        return _show_value(v) + (f" ({q})" if q else "")
    nums = sorted(uniq, key=lambda x: _num(x[0]))
    lo, hi = _show_value(nums[0][0]), _show_value(nums[-1][0])
    if lo == hi:
        return lo
    varies = {"en": "varies", "hinglish": "alag-alag", "hi": "अलग-अलग"}[lang]
    to = {"en": "to", "hinglish": "se", "hi": "से"}[lang]
    return f"{lo} {to} {hi} ({varies})"


def _plausible(attr: str, value: str) -> bool:
    """A value that can be what the row says: an interest rate is a percentage a bank could charge or pay, a balance
    or rent is a rupee amount. Drops '100% online', '₹1,50,000' read as a rate, a bare '₹'."""
    pct = re.fullmatch(r"\s*(\d{1,2}(?:\.\d+)?)\s*%\s*", value)
    rupees = re.search(r"(?:₹|rs\.?|inr)\s?(\d[\d,]*)", value, re.I)
    amount = int(rupees.group(1).replace(",", "")) if rupees else 0
    if attr == "interest rate":
        return bool(pct) and 0.1 <= float(pct.group(1)) <= 40
    if attr in ("average monthly balance", "minimum balance", "minimum deposit", "locker rent"):
        return amount >= 100 or bool(re.search(r"\b(nil|zero)\b", value, re.I))
    if attr in ("processing fee", "annual fee", "joining fee", "charges", "prepayment charges"):
        return (bool(pct) and float(pct.group(1)) <= 10) or amount >= 1 or bool(re.search(r"\b(nil|free|waived)\b", value, re.I))
    return bool(re.search(r"\d", value))


def page_facts(url: str, title: str, text: str) -> dict[str, list[tuple[str, str]]]:
    by_attr: dict[str, list[tuple[str, str]]] = {}
    for f in extract_facts(url, title, text):
        if f.attribute in SKIP_ATTRS or not _plausible(f.attribute, f.value):
            continue
        quals = f.subject.split("[", 1)[1].rstrip("]") if "[" in f.subject else ""
        by_attr.setdefault(f.attribute, []).append((f.value, quals))
    return by_attr


@dataclass
class Target:
    label: str
    url: str
    title: str
    text: str
    facts: dict[str, list[tuple[str, str]]]


# How a page may talk about a feature without stating a number for it.
# Most specific wording first.
ATTR_WORDS = {
    "average monthly balance": [r"minimum balance", r"monthly balance", r"zero balance"],
    "minimum balance": [r"minimum balance", r"zero balance"],
    "minimum deposit": [r"minimum deposit", r"start with|as little as"],
    "annual fee": [r"annual fee"],
    "processing fee": [r"processing fee"],
    "interest rate": [r"interest rate", r"interest"],
    "prepayment charges": [r"prepayment|prepay"],
}


def _stated_without_number(text: str, attr: str) -> str | None:
    """A short sentence where the page talks about this feature ('There is no minimum balance
    requirement'), quoted as-is, for a cell that has no numeric value."""
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n", text) if x.strip()]
    for pattern in ATTR_WORDS.get(attr, [re.escape(attr)]):
        rx = re.compile(pattern, re.I)
        for sentence in sentences:
            if rx.search(sentence) and len(sentence.split()) <= 25:
                return sentence
    return None


def compare_pages(targets: list[Target], lang: str) -> Table | None:
    """Side-by-side table of the facts each product's own page states. Needs at least one fact
    that every product has, otherwise there is nothing meaningful to compare."""
    if len(targets) < 2 or len({t.url for t in targets}) < len(targets):
        return None
    attrs = [a for a in ATTRIBUTES if any(a in t.facts for t in targets)]
    shared = [a for a in attrs if all(a in t.facts for t in targets)]
    if not shared:
        return None
    attrs = shared + [a for a in attrs if a not in shared]
    missing = {"en": "Not stated on the website", "hinglish": "Website par nahi diya", "hi": "वेबसाइट पर नहीं दिया"}[lang]
    feature = {"en": "Feature", "hinglish": "Feature", "hi": "विशेषता"}[lang]
    def cell(t: Target, a: str) -> str:
        if a in t.facts:
            return _cell(t.facts[a], lang)
        return _stated_without_number(t.text, a) or missing

    rows = [[a[0].upper() + a[1:]] + [cell(t, a) for t in targets] for a in attrs[:6]]
    return Table([feature] + [t.title for t in targets], rows, list(range(1, len(targets) + 1)), "column")


def table_as_text(table: Table) -> str:
    """Bullet version of a comparison table, for text-only clients, read-aloud and the number check."""
    lines = []
    for row in table.rows:
        parts = [f"{table.columns[i + 1]}: {cell} [{table.cites[i]}]" for i, cell in enumerate(row[1:])]
        lines.append(f"- {row[0]}: " + "; ".join(parts))
    return "\n".join(lines)


# ---------------------------------------------------------------------- clarifying questions
def catalog(facts_rows: list[dict], page_titles: list[str]) -> dict[str, set[str]]:
    """{product type: attributes the site states for it}, from the live index's facts and titles."""
    out: dict[str, set[str]] = {}
    for r in facts_rows:
        base = r["subject"].split("[", 1)[0].strip()
        if base and r["attribute"] not in SKIP_ATTRS:
            out.setdefault(base, set()).add(r["attribute"])
    for title in page_titles:
        for p in PRODUCTS:
            if p in title.lower():
                out.setdefault(p, set())
    return out


ASK_TYPE = {
    "en": "Which type of product are you looking for?",
    "hinglish": "Aap kis tarah ka product dekh rahe hain?",
    "hi": "आप किस तरह का प्रोडक्ट देख रहे हैं?",
}
ASK_PRIORITY = {
    "en": "What matters most to you? Pick one and I'll show what the website says.",
    "hinglish": "Aapke liye sabse zaroori kya hai? Ek chuniye, main website ki jaankari dikhata hoon.",
    "hi": "आपके लिए सबसे ज़रूरी क्या है? एक चुनें, मैं वेबसाइट की जानकारी दिखाता हूँ।",
}
ASK_WHICH = {
    "en": "Looking for a specific product?",
    "hinglish": "Kisi khaas product ke baare mein jaanna hai?",
    "hi": "किसी खास प्रोडक्ट के बारे में जानना है?",
}


def _q_suitable(product: str, lang: str) -> str:
    return {"en": f"Which {product} is suitable for me?", "hinglish": f"Mere liye kaunsa {product} sahi hai?",
            "hi": f"मेरे लिए कौन सा {product} सही है?"}[lang]


def _q_attr(attr: str, product: str, lang: str) -> str:
    if attr in ("charges", "शुल्क"):
        return {"en": f"What are the charges for {product}?", "hinglish": f"{product} ke charges kya hain?",
                "hi": f"{product} के शुल्क क्या हैं?"}[lang]
    return {"en": f"What is the {attr} for {product}?", "hinglish": f"{product} ka {attr} kya hai?",
            "hi": f"{product} का {attr} क्या है?"}[lang]


def _q_docs(product: str, lang: str) -> str:
    return {"en": f"What documents do I need for a {product}?",
            "hinglish": f"{product} ke liye kaunse documents chahiye?",
            "hi": f"{product} के लिए कौन से दस्तावेज़ चाहिए?"}[lang]


def _option(label: str, message: str) -> dict:
    return {"label": label, "message": message}


def clarify_suitable(question: str, cat: dict[str, set[str]], lang: str) -> dict | None:
    """'Which account suits me?': ask what kind of product, or what matters most for that product."""
    asked = [p for p in products_in(question) if p in cat]
    if not asked:
        kind = re.search(r"\b(account|card|loan|deposit)s?\b", question.lower())  # "which account..."
        of_kind = [p for p in cat if kind and kind.group(1) in p]
        if not of_kind and re.search(r"\b(save|saving|savings|invest|investment|bachat|bacha|nivesh)\b|बचत|निवेश", question.lower()):
            of_kind = [p for p in cat if re.search(r"account|deposit", p)]       # saving money: accounts and deposits
        types = (of_kind if len(of_kind) >= 2 else list(cat))[:4]
        if len(types) < 2:
            return None
        return {"question": ASK_TYPE[lang], "asks": "type",
                "options": [_option(p[0].upper() + p[1:], _q_suitable(p, lang)) for p in types]}
    product = asked[0]
    attrs = [a for a in ATTRIBUTES if a in cat[product] and a not in SKIP_ATTRS][:3]
    options = [_option(a[0].upper() + a[1:], _q_attr(a, product, lang)) for a in attrs]
    options.append(_option({"en": "Documents needed", "hinglish": "Documents", "hi": "दस्तावेज़"}[lang],
                           _q_docs(product, lang)))
    return {"question": ASK_PRIORITY[lang], "asks": "priority", "options": options}


def clarify_ambiguous(question: str, cat: dict[str, set[str]], lang: str) -> dict | None:
    """'Interest rate kya hai?' with no product named: offer the products that have that fact."""
    if products_in(question):
        return None
    attr = attribute_in(question)
    if not attr:
        return None
    if attr == "charges":
        have = [p for p, attrs in cat.items() if any(re.search(r"fee|charge|rent|markup", a) for a in attrs)]
        label_attr = {"en": "charges", "hinglish": "charges", "hi": "शुल्क"}[lang]
    else:
        have = [p for p, attrs in cat.items() if attr in attrs]
        label_attr = attr
    if len(have) < 2:
        return None
    return {"question": ASK_WHICH[lang], "asks": "product",
            "options": [_option(p[0].upper() + p[1:], _q_attr(label_attr, p, lang)) for p in have[:4]]}


def has_devanagari(s: str) -> bool:
    return bool(DEVANAGARI_RX.search(s))


__all__ = ["Table", "Target", "rows_to_table", "compare_pages", "compare_targets", "catalog",
           "clarify_suitable", "clarify_ambiguous", "page_facts", "products_in", "table_as_text",
           "has_devanagari"]
