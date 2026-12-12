"""Language detection (English / Hindi / Hinglish), tokenisation, and query normalisation:
Hindi and Hinglish banking words are mapped to the English terms used on the website, and
misspellings are corrected against the index vocabulary."""

from __future__ import annotations

import re
import unicodedata
from difflib import get_close_matches

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
TOKEN_RX = re.compile(r"[ऀ-ॿ]+|[a-z0-9₹%]+(?:\.[0-9]+)?", re.I)

# Common Roman-script Hindi function words; their density marks a message as Hinglish.
HINGLISH_MARKERS = {
    "kya", "hai", "hain", "h", "kaise", "kitna", "kitni", "kitne", "ke", "ki", "ka", "ko", "se", "liye", "lie",
    "mujhe", "mera", "meri", "mere", "chahiye", "nahi", "nhi", "kaun", "kaunsa", "konsa", "mein", "me", "karna",
    "karu", "karun", "kar", "kare", "karein", "bhi", "aur", "ya", "batao", "bataiye", "btao", "hota", "hoti",
    "hoga", "milta", "milti", "milega", "sakta", "sakte", "sakti", "kab", "kahan", "kyu", "kyun", "apna", "apne",
    "wala", "wali", "raha", "rahi", "ho", "gaya", "gayi", "tha", "thi", "yeh", "ye", "woh", "wo", "iska", "uska",
    "par", "pe", "hum", "aap", "tum", "jaankari", "jankari", "kripya", "plz",
}

# Markers that are also English words or common abbreviations: they count only next to a clearly Hindi word.
AMBIGUOUS_MARKERS = {"me", "h", "ho", "par", "pe", "ya", "ye", "kar", "wo", "plz", "hum", "tum"}

# Hindi / Hinglish -> English search terms (as used on bank web pages).
GLOSSARY: dict[str, str] = {
    "netbanking": "net banking", "internetbanking": "internet banking", "mobilebanking": "mobile banking",
    # Roman Hindi
    "byaj": "interest", "byaaj": "interest", "biyaj": "interest", "khata": "account", "khaata": "account",
    "khate": "account", "kholna": "open", "kholne": "open", "kholu": "open", "khole": "open",
    "shulk": "charges", "fees": "fee", "charge": "charges", "dastavez": "documents", "dastavej": "documents",
    "kagaz": "documents", "kagzat": "documents", "kaagaz": "documents", "documents": "documents",
    "paisa": "money", "paise": "money", "rakam": "amount", "jama": "deposit", "nikasi": "withdrawal",
    "nikalna": "withdraw", "karz": "loan", "karza": "loan", "rin": "loan", "ghar": "home", "makan": "home",
    "gaadi": "car", "gadi": "car", "suvidha": "facility", "yojana": "scheme", "niyam": "rules",
    "patrata": "eligibility", "yogyata": "eligibility", "umar": "age", "umr": "age", "budhe": "senior",
    "buzurg": "senior", "varishth": "senior", "naagrik": "citizen", "nagrik": "citizen", "shikayat": "complaint",
    "sampark": "contact", "band": "block", "kho": "lost", "chori": "stolen", "badalna": "change",
    "minimum": "minimum", "nyuntam": "minimum",
    "jurmana": "penalty", "todne": "withdrawal", "todna": "withdrawal", "todu": "withdrawal", "jaldi": "premature",
    "farak": "difference", "fark": "difference", "antar": "difference", "complain": "complaint",
    "eligible": "eligibility", "crd": "card", "fe": "fee", "yr": "year", "yrs": "years", "fixd": "fixed",
    "wrongly": "wrong", "debited": "debit", "balance": "balance", "baki": "balance", "dar": "rate",
    "avadhi": "tenure", "samay": "tenure", "saal": "years", "mahina": "month", "mahine": "months",
    "fd": "fixed deposit", "rd": "recurring deposit", "kyc": "kyc", "atm": "atm",
    "pension": "pension", "pensioner": "pensioner", "bachat": "savings",
    "intrest": "interest", "intrst": "interest", "acount": "account", "acc": "account", "a/c": "account",
    "crdit": "credit", "credt": "credit", "debit": "debit", "kard": "card",
    # Devanagari
    "ब्याज": "interest", "खाता": "account", "खाते": "account", "खोलना": "open", "खोलने": "open",
    "शुल्क": "charges", "फीस": "fee", "दस्तावेज": "documents", "दस्तावेज़": "documents", "कागज": "documents",
    "पैसा": "money", "जमा": "deposit", "निकासी": "withdrawal", "ऋण": "loan", "लोन": "loan", "कर्ज": "loan",
    "घर": "home", "गाड़ी": "car", "योजना": "scheme", "पात्रता": "eligibility", "योग्यता": "eligibility",
    "उम्र": "age", "वरिष्ठ": "senior", "नागरिक": "citizen", "शिकायत": "complaint", "संपर्क": "contact",
    "बंद": "block", "कार्ड": "card", "क्रेडिट": "credit", "डेबिट": "debit", "बचत": "savings",
    "दर": "rate", "अवधि": "tenure", "न्यूनतम": "minimum", "बैलेंस": "balance", "सावधि": "fixed",
    "एफडी": "fixed deposit", "केवाईसी": "kyc", "शाखा": "branch", "एटीएम": "atm", "पेंशन": "pension",
    "जुर्माना": "penalty", "तोड़ने": "withdrawal", "तोड़ना": "withdrawal", "एसएमएस": "sms", "अलर्ट": "alert",
    "वीडियो": "video", "मोबाइल": "mobile", "नंबर": "number", "ब्रांच": "branch",
    # English banking words written in Devanagari
    "आरडी": "recurring deposit", "यूपीआई": "upi", "करंट": "current", "अकाउंट": "account", "पर्सनल": "personal",
    "होम": "home", "सेविंग्स": "savings", "बेसिक": "basic", "क्लासिक": "classic", "प्लैटिनम": "platinum",
    "प्रीमियम": "premium", "लाभार्थी": "beneficiary", "लॉकर": "locker", "प्रीपेमेंट": "prepayment",
    "ईएमआई": "emi", "नेट": "net", "बैंकिंग": "banking", "पासवर्ड": "password", "सीमा": "limit", "लिमिट": "limit",
    "दैनिक": "daily", "रोज़": "daily", "रोज": "daily", "प्रोसेसिंग": "processing", "चुकाने": "prepayment",
    "ऑफ़र": "offer", "ऑफर": "offer",
    "chukane": "prepayment", "chukana": "prepayment", "naye": "new", "naya": "new", "ghante": "hours",
    # Everyday Hindi and Hinglish banking words (verbs, nouns, loanwords) so all three languages search alike
    "खोया": "lost", "खोयी": "lost", "खो": "lost", "चोरी": "stolen", "ब्लॉक": "block", "अनब्लॉक": "unblock",
    "आवेदन": "apply", "अप्लाई": "apply", "सालाना": "annual", "वार्षिक": "annual", "नॉमिनी": "nominee",
    "नामांकित": "nominee", "जोड़ें": "add", "जोड़ना": "add", "जोड़े": "add", "अपडेट": "update", "बदलें": "change",
    "बदलना": "change", "एनआरई": "nre", "एनआरओ": "nro", "अंतर": "difference", "फर्क": "difference",
    "धोखाधड़ी": "fraud", "फ्रॉड": "fraud", "लेनदेन": "transaction", "लेन-देन": "transaction", "ट्रांजैक्शन": "transaction",
    "कस्टमर": "customer", "केयर": "care", "ग्राहक": "customer", "सेवा": "service", "चेक": "cheque", "बाउंस": "bounce",
    "चार्ज": "charges", "गोल्ड": "gold", "सोना": "gold", "चालू": "current", "राशि": "amount", "रकम": "amount",
    "निकाल": "withdraw", "निकालना": "withdraw", "निकालें": "withdraw", "भेज": "transfer", "भेजना": "transfer",
    "ट्रांसफर": "transfer", "पता": "address", "आधार": "aadhaar", "पैन": "pan", "ऐप": "app", "बीमा": "insurance",
    "निवेश": "investment", "डिपॉजिट": "deposit", "फिक्स्ड": "fixed", "रेकरिंग": "recurring", "आवर्ती": "recurring",
    "प्रक्रिया": "process", "ऑनलाइन": "online", "पिन": "pin", "स्टेटमेंट": "statement", "पासबुक": "passbook",
    "रिवॉर्ड": "reward", "पॉइंट्स": "points", "लाउंज": "lounge", "कार": "car", "गृह": "home", "व्यक्तिगत": "personal",
    "दस्तावेजों": "documents", "कागजात": "documents", "कटौती": "deduction", "टीडीएस": "tds", "विदेश": "abroad",
    "मुद्रा": "currency", "फॉरेक्स": "forex", "रेट": "rate", "ब्याजदर": "interest rate", "समय": "tenure",
    "nikal": "withdraw", "nikalna": "withdraw", "nikale": "withdraw", "nikalein": "withdraw", "bhej": "transfer",
    "bhejna": "transfer", "bhejo": "transfer", "shuru": "open", "jodna": "add", "jode": "add", "jodein": "add",
    "badle": "change", "badlein": "change", "badalne": "change", "sona": "gold", "gold": "gold", "chalu": "current",
    "salana": "annual", "saalana": "annual", "pata": "address", "dhokha": "fraud", "dhokhadhadi": "fraud",
    "lenden": "transaction", "len-den": "transaction", "bima": "insurance", "niwesh": "investment", "nivesh": "investment",
    "videsh": "abroad", "katauti": "deduction", "kat": "deduction",
    # farming
    "kisan": "kisan farmer agri", "kisaan": "kisan farmer agri", "kisano": "kisan farmer agri", "kisanon": "kisan farmer agri",
    "किसान": "kisan farmer agri", "किसानों": "kisan farmer agri", "kheti": "agri agriculture farm", "khet": "farm",
    "खेती": "agri agriculture farm", "खेत": "farm", "krishi": "agri agriculture", "कृषि": "agri agriculture",
    "farmer": "farmer agri", "farmers": "farmer agri", "farming": "farm agri", "agriculture": "agri agriculture",
    "agricultural": "agri agriculture", "ट्रैक्टर": "tractor", "tractor": "tractor",
}

# Words that frame a question rather than name what it is about.
META_WORDS = {
    "explain", "simple", "simply", "language", "meaning", "means", "mean", "suitable", "compare", "comparison",
    "latest", "find", "where", "required", "require", "need", "needed", "needs", "kind", "type", "types", "two",
    "both", "between", "difference", "best", "better", "right", "know", "want", "give", "show", "list",
    "details", "detail", "information", "info", "words", "easy", "terms", "term", "available", "offer",
    "offers", "provide", "provides", "current", "new", "steps", "process", "procedure", "do", "next", "anyone",
    "someone", "really", "thing", "things", "word", "kaun", "kaunsa", "konsa", "kahan", "kab", "kitna", "kitni",
    "kitne", "milta", "milti", "chahiye", "kaise", "batao", "bataye", "unable", "complete", "what", "should",
}

HINDI_STOPWORDS = {
    "पर", "कितना", "कितनी", "कितने", "मिलता", "मिलती", "है", "हैं", "क्या", "के", "की", "का", "को", "में", "से", "लिए",
    "और", "या", "कैसे", "मुझे", "मेरा", "मेरी", "यह", "वह", "कौन", "कौनसा", "होता", "होती", "बताएं", "बताएँ", "बताइए",
    "चाहिए", "कहाँ", "कब", "करें", "करना", "सकते", "सकता", "जानकारी", "हो", "एक",
}

STOPWORDS = HINDI_STOPWORDS | {
    "the", "a", "an", "wat", "wht", "is", "are", "of", "to", "for", "in", "on", "and", "or", "what", "which", "how", "do", "does",
    "i", "my", "me", "can", "you", "your", "with", "be", "it", "this", "that", "at", "by", "from", "as", "about",
    "please", "tell", "much", "any", "there", "get", "have", "has", "will", "should", "would", "could", "we",
    "am", "im", "was", "were", "been", "being", "did", "done", "doing", "who", "whom", "whose", "why", "when",
    "if", "then", "than", "so", "not", "no", "yes", "all", "some", "more", "most", "other", "also", "just", "only",
    "very", "into", "out", "up", "down", "over", "after", "before", "again", "here", "now", "our", "us", "them",
} | HINGLISH_MARKERS | META_WORDS


def fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def tokenize(text: str) -> list[str]:
    return TOKEN_RX.findall(fold(text))


def stem(tok: str) -> str:
    """Very light English plural folding: documents->document, charges->charge, policies->policy."""
    if len(tok) > 4 and tok.isascii() and tok.isalpha():
        if tok.endswith("ies"):
            return tok[:-3] + "y"
        if tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
            return tok[:-1]
    return tok


def detect_language(text: str) -> str:
    """Return 'hi' (Devanagari), 'hinglish' (Roman Hindi mixed with English) or 'en'."""
    if not text.strip():
        return "en"
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if DEVANAGARI.match(c)) / len(letters) > 0.3:
        return "hi"
    toks = [t for t in tokenize(text) if t.isalpha()]
    if not toks:
        return "en"
    if not any(t in HINGLISH_MARKERS and t not in AMBIGUOUS_MARKERS for t in toks):
        return "en"  # "tell me about cards", "pay my bill" are English: "me", "pay" alone are not Hindi
    hits = sum(1 for t in toks if t in HINGLISH_MARKERS)
    if hits >= 2 or (len(toks) <= 4 and hits >= 1) or hits / len(toks) >= 0.2:
        return "hinglish"
    return "en"


# Customer wording -> the words banks print on their fee schedules and terms. Each match ADDS the bank's terms to
# the search (the customer's own words stay), so "cash withdrawal fee on a credit card" also finds "Cash Advance
# Charges". (pattern, bank terms, only when this also appears)
BANK_TERMS: list[tuple[re.Pattern, str, re.Pattern | None]] = [
    (re.compile(r"\bcash (withdrawal|nikal\w*)|\bwithdraw\w* cash", re.I), "cash advance", re.compile(r"credit", re.I)),
    (re.compile(r"\blate (fee|fees|fine|charge|charges)\b", re.I), "late payment charges", None),
    (re.compile(r"\b(break\w*|tod\w*|close\w*|withdraw\w*) (my |the |an? )?(fd|fixed deposit)\b|\b(fd|fixed deposit) (tod\w*|break\w*)|\bpremature", re.I),
     "premature withdrawal penalty", re.compile(r"\b(fd|fixed deposit|deposit|rd|recurring)\b", re.I)),
    (re.compile(r"\b(foreclos\w*|pre-?pay\w*|part ?pay\w*|close (my |the )?loan (early|before))", re.I), "foreclosure prepayment charges", None),
    (re.compile(r"\b(bounce\w*|dishono\w*)\b", re.I), "cheque return dishonour", None),
    (re.compile(r"\b(customer care|helpline|toll ?free|call centre|call center|phone number)\b", re.I), "contact call toll free", None),
    (re.compile(r"\binterest on (my )?(credit card|card)|\bcard interest|\boverdue (balance|amount)", re.I), "finance charges revolving credit", re.compile(r"card", re.I)),
]


def normalize_query(text: str, vocab: set[str] | None = None) -> list[str]:
    """Tokens for search: glossary-mapped to English, stopwords removed, typos corrected
    against the index vocabulary when one is given."""
    out: list[str] = []
    english = text + " " + " ".join(GLOSSARY.get(tok, "") for tok in tokenize(text))  # Hindi words, in English
    extra = [terms for rx, terms, need in BANK_TERMS if rx.search(english) and (need is None or need.search(english))]
    if extra:
        text = text + " " + " ".join(extra)
    for tok in tokenize(text):
        mapped = GLOSSARY.get(tok)
        if mapped:
            out.extend(stem(m) for m in mapped.split())
            continue
        if tok in STOPWORDS:
            continue
        tok = stem(tok)
        if vocab and tok not in vocab and len(tok) >= 3 and tok.isalpha():
            fixed = _correct(tok, vocab)
            if fixed is None:
                continue
            for t in fixed:
                if t not in STOPWORDS:  # "wat" -> "what" is a stopword like any other
                    out.append(t)
            continue
        out.append(tok)
    return out


# Words customers type most in banking questions. A misspelling is matched against these first, and only against
# words starting with the same letter: "lone" -> "loan" (not "clone"), "crad" -> "card", "chnage" -> "change".
BANK_LEXICON = {
    "account", "address", "advance", "annual", "apply", "balance", "banking", "beneficiary", "block", "branch",
    "card", "cash", "change", "charge", "cheque", "close", "credit", "customer", "debit", "deposit", "document",
    "eligibility", "eligible", "fee", "fixed", "gold", "home", "interest", "limit", "loan", "locker", "minimum",
    "mobile", "nominee", "number", "open", "password", "payment", "penalty", "personal", "pin", "rate", "recurring",
    "reset", "saving", "savings", "senior", "statement", "tax", "transfer", "update", "vehicle", "withdrawal",
}


def _swap_ratio(a: str, b: str) -> float:
    """Similarity that counts one swap of neighbouring letters ("crad"/"card") as a single small slip."""
    from difflib import SequenceMatcher
    best = SequenceMatcher(None, a, b).ratio()
    for i in range(len(a) - 1):
        swapped = a[:i] + a[i + 1] + a[i] + a[i + 2:]
        if swapped == b:
            return max(best, 0.9)
    return best


def _correct(tok: str, vocab: set[str]) -> list[str] | None:
    """A misspelt word -> its likely word(s); [tok] unchanged when nothing is close enough."""
    lex = [w for w in BANK_LEXICON if w[0] == tok[0] and abs(len(w) - len(tok)) <= 2]
    scored = sorted(((_swap_ratio(tok, w), w) for w in lex), reverse=True)
    if scored and scored[0][0] >= 0.75 and len(tok) >= 4:  # "car" is a word, not a misspelt "card"
        return [scored[0][1]]
    for i in range(3, len(tok) - 2):  # "netbanking" -> "net banking"
        if tok[:i] in vocab and tok[i:] in vocab:
            return [tok[:i], tok[i:]]
    if len(tok) >= 4:
        same = [w for w in vocab if w[:1] == tok[:1] and abs(len(w) - len(tok)) <= 2]
        match = get_close_matches(tok, same, n=1, cutoff=0.8)
        if match:
            return [match[0]]
    return [tok]
