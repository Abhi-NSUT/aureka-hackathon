"""Loan EMI and fixed-deposit maturity calculators.

The customer supplies every input, including the interest rate: the assistant never fills in a
rate on its own. If the website states exactly one rate for the product, that rate is offered as
a hint with its source, and the customer chooses whether to use it.

Results are estimates from standard formulas:
- EMI: reducing-balance loan, monthly instalments: P·r·(1+r)^n / ((1+r)^n − 1), r = annual rate / 12.
- FD: interest compounded quarterly (the usual practice of Indian banks) for tenures of 6 months
  or more, and simple interest for shorter tenures. Tax (TDS) is not deducted.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass

EMI_RX = re.compile(r"\bemi\b|\bemis\b|monthly instal+ments?|\bkisht\b|किस्त|ईएमआई", re.I)
FD_RX = re.compile(r"\bfds?\b|fixed deposit|\bdeposit\b|सावधि जमा|एफडी", re.I)
CALC_WORD_RX = re.compile(r"calculat|calculator|\bhisab\b|\bhisaab\b|गणना|कैलकुलेटर", re.I)
FD_RETURN_RX = re.compile(
    r"maturity|kitna milega|kitne milenge|kitna banega|how much (will|would|do) i (get|earn|receive)|"
    r"\breturns?\b|interest (will|would) i (get|earn)|byaa?j kitna|कितना मिलेगा|परिपक्वता", re.I)
EARN_RX = re.compile(r"how much (will|would|can|do) i (earn|make)|(interest|returns?) (will|would|can) i (earn|get)|"
                     r"kitna kama|kitni kamai|kitna byaa?j milega|कितना कमा|कितना ब्याज मिलेगा", re.I)
PRODUCT_WORD_RX = re.compile(r"saving|account|loan|card|deposit|\bfd\b|\brd\b|cashback|reward|khata|खाता|लोन|कार्ड|जमा", re.I)
HOW_MUCH_RX = re.compile(r"how much|kitni|kitna|कितनी|कितना", re.I)

AMOUNT_RX = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(crore|cr|lakhs?|lacs?|lac|l\b|k\b|thousand|hazaar|hazar|करोड़|लाख|हज़ार)?",
    re.I)
RATE_RX = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent|pc\b|प्रतिशत)", re.I)
TENURE_RX = re.compile(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|saal|sal|varsh|वर्ष|साल|months?|mahine|mahina|महीने|महीना)", re.I)
MULT = {"crore": 1e7, "cr": 1e7, "करोड़": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5,
        "लाख": 1e5, "k": 1e3, "thousand": 1e3, "hazaar": 1e3, "hazar": 1e3, "हज़ार": 1e3}

LIMITS = {"amount": (100.0, 1e10), "rate": (0.01, 36.0), "emi_months": (1, 480), "fd_months": (1, 120)}


@dataclass
class CalcRequest:
    kind: str                      # "emi" | "fd"
    amount: float | None = None
    rate: float | None = None      # % per year
    months: int | None = None

    def complete(self) -> bool:
        return None not in (self.amount, self.rate, self.months)


# ---------------------------------------------------------------------- parsing
def detect(text: str) -> str | None:
    """'emi', 'fd', 'any' (a calculator was asked for, type unclear) or None (a normal question)."""
    has_amount = parse(text, "emi").amount is not None
    if EMI_RX.search(text) and (CALC_WORD_RX.search(text) or has_amount or HOW_MUCH_RX.search(text)):
        return "emi"
    if FD_RX.search(text) and (CALC_WORD_RX.search(text) or (has_amount and FD_RETURN_RX.search(text))):
        return "fd"
    if CALC_WORD_RX.search(text) and re.search(r"loan|ऋण|लोन", text, re.I):
        return "emi"
    if CALC_WORD_RX.search(text):
        return "any"
    # "How much will I earn?" with no product named: the deposit calculator, not a random rate page
    if EARN_RX.search(text) and not PRODUCT_WORD_RX.search(text):
        return "fd"
    return None


def parse(text: str, kind: str) -> CalcRequest:
    """Pull the amount, rate and tenure the customer typed. Rates and tenures are removed before
    looking for the amount so '8.5%' or '20 years' is never read as money."""
    req = CalcRequest(kind)
    rest = text
    m = RATE_RX.search(rest)
    if m:
        req.rate = float(m.group(1))
        rest = rest[:m.start()] + " " + rest[m.end():]
    m = TENURE_RX.search(rest)
    if m:
        n, unit = float(m.group(1)), m.group(2).lower()
        req.months = round(n if unit.startswith(("month", "mahin", "महीन")) else n * 12)
        rest = rest[:m.start()] + " " + rest[m.end():]
    for m in AMOUNT_RX.finditer(rest):
        value = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        value *= MULT.get(unit, 1)
        # a bare small number is not an amount ("2 cards", "option 1"); money is ≥ ₹100 or has a unit
        if unit or value >= 100 or rest[max(0, m.start() - 4):m.start() + 1].strip().startswith(("₹", "rs", "inr")):
            req.amount = value
            break
    return req


def validate(req: CalcRequest) -> str | None:
    """Returns a problem description, or None if the inputs are in range."""
    lo, hi = LIMITS["amount"]
    if req.amount is not None and not lo <= req.amount <= hi:
        return "amount"
    lo, hi = LIMITS["rate"]
    if req.rate is not None and not lo <= req.rate <= hi:
        return "rate"
    lo, hi = LIMITS["emi_months" if req.kind == "emi" else "fd_months"]
    if req.months is not None and not lo <= req.months <= hi:
        return "tenure"
    return None


# ---------------------------------------------------------------------- formulas
@dataclass
class EmiResult:
    emi: float
    total_interest: float
    total_payment: float


@dataclass
class FdResult:
    maturity: float
    interest: float
    compounding: str               # "quarterly" | "simple"


def emi(amount: float, rate: float, months: int) -> EmiResult:
    r = rate / 1200
    e = round(amount / months if r == 0 else amount * r * (1 + r) ** months / ((1 + r) ** months - 1), 2)
    total = e * months  # from the rounded EMI, so EMI × months adds up to the total shown
    return EmiResult(e, round(total - amount, 2), round(total, 2))


def fd(amount: float, rate: float, months: int) -> FdResult:
    if months < 6:
        interest = amount * rate / 100 * months / 12
        return FdResult(round(amount + interest, 2), round(interest, 2), "simple")
    maturity = amount * (1 + rate / 400) ** (months / 3)
    return FdResult(round(maturity, 2), round(maturity - amount, 2), "quarterly")


def compute(req: CalcRequest) -> dict:
    if not req.complete():
        raise ValueError("amount, rate and tenure are all needed")
    problem = validate(req)
    if problem:
        raise ValueError(f"{problem} is out of range")
    res = emi(req.amount, req.rate, req.months) if req.kind == "emi" else fd(req.amount, req.rate, req.months)
    return asdict(res)


# ---------------------------------------------------------------------- formatting
def rupees(x: float) -> str:
    """Indian digit grouping, whole rupees: 2165420.4 -> ₹21,65,420."""
    s = str(int(round(x)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        s = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head) + "," + tail
    return "₹" + s


def tenure_text(months: int, lang: str) -> str:
    y, m = divmod(months, 12)
    words = {"en": ("year", "years", "month", "months"), "hinglish": ("saal", "saal", "mahina", "mahine"),
             "hi": ("साल", "साल", "महीना", "महीने")}[lang]
    parts = []
    if y:
        parts.append(f"{y} {words[0] if y == 1 else words[1]}")
    if m:
        parts.append(f"{m} {words[2] if m == 1 else words[3]}")
    return " ".join(parts)


def rate_text(rate: float) -> str:
    return f"{rate:g}%"


def describe(req: CalcRequest, res: dict, lang: str) -> str:
    a, r, t = rupees(req.amount), rate_text(req.rate), tenure_text(req.months, lang)
    if req.kind == "emi":
        e, ti, tp = rupees(res["emi"]), rupees(res["total_interest"]), rupees(res["total_payment"])
        return {
            "en": f"For a loan of {a} at {r} a year for {t}:\n- Monthly EMI: {e}\n- Total interest: {ti}\n- Total you pay: {tp}",
            "hinglish": f"{a} ke loan par {r} saalana byaj aur {t} ke liye:\n- Mahine ki EMI: {e}\n- Kul byaj: {ti}\n- Kul bhugtan: {tp}",
            "hi": f"{a} के लोन पर {r} सालाना ब्याज और {t} के लिए:\n- मासिक EMI: {e}\n- कुल ब्याज: {ti}\n- कुल भुगतान: {tp}",
        }[lang]
    mat, intr = rupees(res["maturity"]), rupees(res["interest"])
    how = {"quarterly": {"en": "interest compounded every quarter", "hinglish": "byaj har teen mahine jud kar",
                         "hi": "ब्याज हर तिमाही जुड़कर"},
           "simple": {"en": "simple interest", "hinglish": "simple byaj", "hi": "साधारण ब्याज"}}[res["compounding"]][lang]
    return {
        "en": f"For a deposit of {a} at {r} a year for {t} ({how}):\n- Maturity amount: {mat}\n- Interest earned: {intr}",
        "hinglish": f"{a} ki FD par {r} saalana byaj aur {t} ke liye ({how}):\n- Maturity par milega: {mat}\n- Kul byaj: {intr}",
        "hi": f"{a} की FD पर {r} सालाना ब्याज और {t} के लिए ({how}):\n- परिपक्वता राशि: {mat}\n- कुल ब्याज: {intr}",
    }[lang]


ESTIMATE_NOTE = {
    "en": "This is an estimate from the numbers you gave, not an offer. The bank's actual figures depend on its "
          "current rates and terms{tax}.",
    "hinglish": "Yeh aapke diye numbers se ek anumaan hai, offer nahi. Bank ke asli figures uske current rates aur "
                "terms par nirbhar karte hain{tax}.",
    "hi": "यह आपके दिए आंकड़ों से एक अनुमान है, ऑफ़र नहीं। बैंक के वास्तविक आंकड़े उसकी मौजूदा दरों और शर्तों पर निर्भर "
          "करते हैं{tax}।",
}
TAX = {"en": "; tax (TDS) is not deducted", "hinglish": "; tax (TDS) ghataya nahi gaya hai",
       "hi": "; टैक्स (TDS) नहीं घटाया गया है"}

ASK_INPUTS = {
    "emi": {"en": "I can work out the EMI. Fill in the loan amount, interest rate and tenure below.",
            "hinglish": "Main EMI nikaal sakta hoon. Neeche loan amount, byaj dar aur avadhi bhariye.",
            "hi": "मैं EMI निकाल सकता हूँ। नीचे लोन राशि, ब्याज दर और अवधि भरें।"},
    "fd": {"en": "I can work out the maturity amount. Fill in the deposit amount, interest rate and tenure below.",
           "hinglish": "Main maturity amount nikaal sakta hoon. Neeche deposit amount, byaj dar aur avadhi bhariye.",
           "hi": "मैं परिपक्वता राशि निकाल सकता हूँ। नीचे जमा राशि, ब्याज दर और अवधि भरें।"},
}
ASK_WHICH = {"en": "Which calculator do you need?", "hinglish": "Kaunsa calculator chahiye?",
             "hi": "आपको कौन सा कैलकुलेटर चाहिए?"}
OUT_OF_RANGE = {"en": "Please check the {field}: it looks out of range.",
                "hinglish": "Kripya {field} check karein: yeh sahi range mein nahi lag raha.",
                "hi": "कृपया {field} जाँचें: यह सही सीमा में नहीं लगता।"}
RATE_HINT = {"en": "The website states {rate} for {product}.", "hinglish": "Website par {product} ke liye {rate} diya hai.",
             "hi": "वेबसाइट पर {product} के लिए {rate} दिया है।"}
