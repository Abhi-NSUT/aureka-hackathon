"""Product catalogue, built automatically from the website's own page structure (paths and titles).

Broad questions ("loans for farmers", "what credit cards do you have?", "kaun kaun se account hain?") are
answered with a list of the matching products, each with a line from its own page and a citation. Questions
about one product or one aspect of it (rates, documents, fees) keep the normal answer."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..lang import META_WORDS, STOPWORDS, normalize_query

KINDS = {"loan": "loan", "loans": "loan", "account": "account", "accounts": "account", "card": "card",
         "cards": "card", "deposit": "deposit", "deposits": "deposit"}
# Pages that are not product pages.
SKIP_RX = re.compile(r"/(support|contact-us|faqs?|blogs?|interest-rates?|emi-calculator|calculators?|privacy|disclaimer|"
                     r"campaigns?|careers|investors?|about-us|sitemap|apply|notices?|news|press|media|grievance)\b|"
                     r"(-faq|faqs|terms|condition|policy|calculator|-rates)(\b|$)", re.I)
# Words that ask about one aspect of a product: such questions get the normal answer.
ASPECTS = {"rate", "interest", "fee", "charge", "charges", "document", "documents", "eligibility", "eligible", "apply",
           "tenure", "limit", "minimum", "maximum", "balance", "emi", "processing", "penalty", "prepayment", "age",
           "amount", "process", "step", "close", "block", "benefit", "feature", "tax", "tds", "nominee", "kyc",
           "statement", "renew", "maturity", "withdraw", "withdrawal", "transfer", "pin", "annual", "pay", "bill",
           "redeem", "enable", "international", "convert", "top", "topup", "existing", "prepay", "foreclose",
           "foreclosure", "disburse", "disbursed", "miss", "happen", "quickly", "online", "open", "start", "update",
           "money", "deposit"}
GENERIC = {"bank", "offer", "give", "dete", "deta", "milta", "milte", "milega", "available", "have", "provide",
           "get", "chahiye", "lena", "liye", "option", "options", "type", "types", "kind", "kinds", "list", "all",
           "which", "what", "kaun", "kaunsa", "konse", "kaunse", "new", "best", "good"}
LIST_RX = re.compile(r"\b(tell me about (your |the )?(loans|accounts|cards|deposits)|types? of|kinds? of|list (of|all)|what (all |other )?(\w+ ){0,2}(loans|accounts|cards|deposits)|"
                     r"which (\w+ ){0,2}(loans|accounts|cards|deposits)|(loans|accounts|cards|deposits) (do you|does the bank|are) "
                     r"(offer|have|available)|kaun ?kaun|kaun ?se|konse|kaunse|options)\b|(कौन ?कौन|कौन से|प्रकार)", re.I)
OFFER_RX = re.compile(r"\b(do you (offer|have|give|provide)|does the bank (offer|have|give)|is there (a|an|any)|are there( any)?|"
                      r"kya aap\b.{0,30}\b(dete|deti|dete ho|milta|milti)|aapke (paas|yahan))\b|(क्या आप.{0,30}(देते|देती))", re.I)
ASKING_RX = re.compile(r"\b(how|what|why|when|where|can|could|is|are|does|do|will|should|kya|kaise|kitna|kitni|kab|kyu|kyon)\b|"
                       r"(क्या|कैसे|कितना|कितनी|कब|क्यों)", re.I)

NAMES = {"loan": {"en": "loans", "hinglish": "loans", "hi": "लोन"},
         "account": {"en": "accounts", "hinglish": "accounts", "hi": "खाते"},
         "card": {"en": "cards", "hinglish": "cards", "hi": "कार्ड"},
         "deposit": {"en": "deposits", "hinglish": "deposits", "hi": "जमा योजनाएँ"}}
LEAD = {"en": "The bank's website lists these {kinds}:", "hinglish": "Bank ki website par yeh {kinds} hain:",
        "hi": "बैंक की वेबसाइट पर ये {kinds} हैं:"}
TAIL = {"en": "Ask about any one of them for its rates, documents or eligibility.",
        "hinglish": "Kisi ek ke rates, documents ya eligibility ke baare mein poochiye.",
        "hi": "किसी एक की दरें, दस्तावेज़ या पात्रता के बारे में पूछें।"}


TELL = {"en": "Tell me about {t}", "hinglish": "{t} ke baare mein batao", "hi": "{t} के बारे में बताइए"}
ASK_ONE = {"en": "Which one would you like to know more about?", "hinglish": "Kiske baare mein aur jaanna hai?",
           "hi": "आप किसके बारे में और जानना चाहेंगे?"}
NO_RANKING = {"en": "The website doesn't rank its products against each other, and the best choice depends on your needs. "
                    "Pick one to see its rates, charges and eligibility:",
              "hinglish": "Website products ki ranking nahi deti, aur sahi choice aapki zaroorat par nirbhar hai. "
                          "Kisi ek ko chuniye, uske rates, charges aur eligibility dekhne ke liye:",
              "hi": "वेबसाइट प्रोडक्ट्स की रैंकिंग नहीं देती, और सही चुनाव आपकी ज़रूरत पर निर्भर है। "
                    "दरें, शुल्क और पात्रता देखने के लिए किसी एक को चुनें:"}


def options(products: list["Product"], lang: str, n: int = 4) -> list[dict]:
    """Tappable follow-ups, one per product."""
    return [{"label": p.title, "message": TELL[lang].format(t=p.title)} for p in products[:n]]


def of_kind(question: str, products: list["Product"], limit: int = 4, vocab: set[str] | None = None) -> list["Product"]:
    """The products of the one kind a vague question asks about ("which credit card", "which loan is cheapest"),
    best matches for its other words first; [] if it names no kind, or several."""
    toks = set(normalize_query(question, vocab))
    asked = {KINDS[t] for t in toks if t in KINDS}
    if len(asked) != 1:
        return []
    kind = asked.pop()
    quals = {q for q in toks - KINDS.keys() - STOPWORDS - META_WORDS - ASPECTS - GENERIC if len(q) > 2 and not q.isdigit()}
    same = [p for p in products if p.kind == kind]
    found = [p for p in same if quals & p.tokens] or same
    found.sort(key=lambda p: (-len(quals & p.tokens), p.depth, p.title))
    seen, picked = set(), []
    for p in found:
        if p.title.lower() not in seen:
            seen.add(p.title.lower())
            picked.append(p)
    return picked[:limit] if len(picked) >= 2 else []


@dataclass
class Product:
    url: str
    title: str
    kind: str
    tokens: set[str]
    title_tokens: set[str]
    blurb: str
    depth: int


def _blurb(title: str, text: str) -> str:
    for line in text.split("\n")[1:12]:
        line = line.strip()
        if (4 <= len(line.split()) <= 30 and line.lower() != title.lower()
                and not re.search(r"\b(enter|mobile number|otp|click|apply now|download)\b", line, re.I)):
            return line if len(line) <= 160 else line[:157].rsplit(" ", 1)[0] + "…"
    return ""


def build(pages: list[tuple[str, str, str]]) -> list[Product]:
    out = []
    for url, title, text in pages:
        path = re.sub(r"https?://[^/]+", "", url).rstrip("/")
        segs = [s for s in path.lower().split("/") if s]
        if len(segs) < 2 or SKIP_RX.search(path) or re.search(r"\.(pdf|docx?|xlsx?)$", path, re.I):  # documents, not products
            continue
        words = set(re.findall(r"[a-z]+", " ".join(segs[-2:]) + " " + title.lower()))
        kinds = {KINDS[w] for w in words if w in KINDS}
        if len(kinds) != 1:
            continue
        toks = set(normalize_query(title + " " + " ".join(segs[1:]).replace("-", " ")))
        out.append(Product(url, title.strip(), kinds.pop(), toks, set(normalize_query(title)), _blurb(title, text), len(segs)))
    return out


def match(question: str, products: list[Product], limit: int = 8,
          vocab: set[str] | None = None) -> tuple[str, list[Product]] | None:
    toks = set(normalize_query(question, vocab))
    asked = {KINDS[t] for t in toks if t in KINDS}
    if len(asked) != 1 or toks & ASPECTS:
        return None                                   # one aspect or action of a product: normal answer
    kind = asked.pop()
    listing = bool(LIST_RX.search(question))
    offering = bool(OFFER_RX.search(question))
    content = toks - STOPWORDS
    phrase = len(content) <= 4 and not ASKING_RX.search(question)   # "loans for farmers", "nri fd"
    if not (listing or offering or phrase):
        return None
    quals = toks - KINDS.keys() - STOPWORDS - META_WORDS - ASPECTS - GENERIC
    quals = {q for q in quals if len(q) > 2 and not q.isdigit()}
    if not quals and not listing:
        return None
    same = [p for p in products if p.kind == kind]
    # Names one product ("agri business loan"): at least two of the customer's own words all appear in one title.
    # One word ("loans for farmers", "NRI accounts") describes a group, even if some title happens to contain it.
    own = [set(normalize_query(w)) - ASPECTS - GENERIC for w in re.findall(r"\w+", question)]
    own = [w for w in own if w and not (w & KINDS.keys()) and not (w <= STOPWORDS | META_WORDS)]
    if not listing and len(own) >= 2 and any(all(w & p.title_tokens for w in own) for p in same):
        return None
    found = [p for p in same if quals & p.tokens] if quals else same
    if len(found) < 2:
        return None
    found.sort(key=lambda p: (-len(quals & p.tokens), p.depth, p.title))
    seen, picked = set(), []
    for p in found:                                   # one entry per product title
        if p.title.lower() not in seen:
            seen.add(p.title.lower())
            picked.append(p)
    return (kind, picked[:limit]) if len(picked) >= 2 else None


def render(kind: str, products: list[Product], lang: str) -> str:
    lines = [LEAD.get(lang, LEAD["en"]).format(kinds=NAMES[kind].get(lang, NAMES[kind]["en"]))]
    for i, p in enumerate(products, 1):
        lines.append(f"- {p.title}" + (f": {p.blurb}" if p.blurb else "") + f" [{i}]")
    lines.append(TAIL.get(lang, TAIL["en"]))
    return "\n".join(lines)
