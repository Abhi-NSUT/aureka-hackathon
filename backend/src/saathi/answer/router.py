"""Intent routing: tell informational questions apart from requests that need a secure
channel or a human. Rules run offline; they are deliberately conservative."""

from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    INFO = "informational"
    ACCOUNT = "account_specific"     # needs the customer's own data
    TRANSACTION = "transaction"      # wants an action performed
    PROBLEM = "problem"              # stuck, failed, complaint
    ADVICE = "advice"                # personal recommendation
    GREETING = "greeting"
    HANDOFF = "handoff"              # wants a person: point to the bank's official channels
    OUT_OF_SCOPE = "out_of_scope"


R = lambda p: re.compile(p, re.I)  # noqa: E731

# Asking how something is done, or a general question, is a request for information even when it names an
# action ("How do I block my card?") or a problem word ("Is TDS deducted on FD interest?").
HOWTO_RX = R(r"\b(how (do|can|should|to|does|will)|how\b.{0,12}\b(i|we|one)\b|what (is|are) the (process|procedure|steps)|"
             r"steps? (to|for)|process (to|for|of)|procedure|kaise|kis tarah|kya process|kya karna)\b|(कैसे|प्रक्रिया)")
GENERAL_Q_RX = R(r"^\s*(is|are|does|do|can|will|what|which|when|where|kya|क्या)\b")
# Something has gone wrong for this customer: always a problem, however it is phrased.
INCIDENT_RX = R(r"\b(lost|stolen|kho gay[ai]|chori ho|unable|not able|can'?t|cannot|failed|failing|stuck|not working|error|"
                r"unauthori[sz]ed|wrong(ly)? debited|debited twice|double debit|deducted (from|twice)|not received|"
                r"nahi ho raha|nahi ho rahi|nahi hua|nahi aaya|atak|paise kat|kat gaye|frozen|why (is|was|has|did) my)\b|"
                r"(नहीं हो रहा|कट गए|कट गया|खो गया|चोरी हो)")
# Without an incident, these words only make it a problem when the message is not a how-to or general question.
TROUBLE_RX = R(r"\b(issue|problem|complaint|complain|fraud|deducted|dikkat|pareshani|shikayat)\b|(शिकायत|समस्या)")
# Wants something done now, or names an amount to move: a transaction even in question form.
DO_IT_RX = R(r"\b(do it for me|kar do|kar dijiye|karwa do|right now|now|immediately|abhi)\b|"
             r"\b(transfer|send|bhej(o|na|do)?)\b.{0,20}(₹|rs\.?|rupees?|\d)")
# Not the bank's business: market tips, forecasts, other banks, general chit-chat.
NOT_BANKING_RX = R(r"\b(stocks?|shares? to buy|share market|sensex|nifty|crypto|bitcoin|forecast|predict|weather|cricket|"
                   r"match score|movie|recipe|cook|poem|joke|election|capital of)\b|prices? (go|going|will go) (up|down)|"
                   r"\b(hdfc|icici|sbi|axis|kotak|yes bank|pnb|bank of baroda|idfc|indusind|bandhan)\b")
OWN_PRODUCT_RX = R(r"\b(loan|account|deposit|fd|rd|card|kyc|upi|net ?banking|locker|demat)\b")

RULES: list[tuple[Intent, re.Pattern]] = [
    (Intent.ACCOUNT, R(r"\b(my|mera|meri|mere|mujhe mera)\b.{0,25}\b(balance|statement|transactions?|account number|emi due|due amount|credit limit|reward points|cibil|loan status|application status|kyc status|outstanding|dues?|limit)\b|"
                       r"\b(my|mera|meri)\b.{0,20}\b(loan|application|card|request)\b.{0,25}\b(approved|approval|sanctioned|status)\b|"
                       r"\bwhen will my\b|"
                       r"\b(statement)\b.{0,15}\b(bhej|send|batao|show|dikhao)|मेरा.{0,15}(बैलेंस|स्टेटमेंट)")),
    (Intent.TRANSACTION, R(r"\b(block|unblock|freeze|activate|deactivate|cancel|close|transfer|send|pay|withdraw|update|change|reset|increase)\b.{0,25}\b(my|mera|meri|mere)\b|"
                           r"\b(transfer|send|bhej(o|na|do)?)\b.{0,20}(₹|rs\.?|rupees?|\d)|"
                           r"\b(card|account|khata)\b.{0,15}\b(band kar(o|do|na)|block kar(o|do))\b|"
                           r"\b(do it for me|kar do|kar dijiye|karwa do)\b")),
    (Intent.PROBLEM, R(INCIDENT_RX.pattern + "|" + TROUBLE_RX.pattern)),
    (Intent.ADVICE, R(r"\bbetter (for|option)\b|\b(or|ya)\b[^?]{0,40}\b(better|behtar|accha|achha)\b|बेहतर")),
    (Intent.ADVICE, R(r"\b(suitable for me|best for me|right for me|should i|recommend|which (one )?(is )?(better|best) for me|where (should|to) i invest|mere liye (kaun|kaunsa|konsa|best|sahi)|mujhe kaunsa|kya lena chahiye|invest kar(u|un|na))\b|"
                      r"(मेरे लिए|मुझे).{0,20}(कौन ?सा|कौनसी|कौन सी).{0,20}(सही|अच्छा|बेहतर|लेना)|(कौन ?सा|कौन सी).{0,25}(सही|बेहतर) (है|रहेगा|रहेगी)")),
    (Intent.GREETING, R(r"^\s*(hi|hello|hey|namaste|namaskar|hii+|good (morning|afternoon|evening)|नमस्ते|नमस्कार|thanks?|thank you|shukriya|dhanyavad|धन्यवाद)[\s!.?।]*$")),
]

BANKING_HINTS = R(r"\b(credit|debit|crd|cards?|fees?|annual|bank|banking|accounts?|khata|deposits?|fd|rd|loans?|kyc|interest|byaj|rates?|charges?|balance|atm|neft|rtgs|imps|upi|cheque|branch|ifsc|emi|savings?|insurance|locker|nominee|statement|pension|senior|tax|documents?|eligib\w*|apply|open|ombudsman|grievance|otp|pin|cvv|net ?banking|app|beneficiar\w*|limits?|transfers?|mutual funds?|sip|nri|nre|nro|fcnr|demat|password|pan|aadhaar|address|mobile|nominee|forex|currency|exchange|tds|gold|lounge|rewards?|phishing|scam|fraud|helpline|customer care|passbook|dd|demand draft|withdraw\w*|transactions?|complain\w*|escalat\w*)\b|"
                    r"(खाता|ब्याज|बैंक|ऋण|लोन|कार्ड|जमा|शुल्क|बचत|शाखा|एफडी|जुर्माना|फीस|केवाईसी|शिकायत|बैलेंस|एसएमएस|आरडी|यूपीआई|अकाउंट|लाभार्थी|लॉकर|ईएमआई|सीमा|एटीएम|एनआरई|एनआरओ|चेक|बाउंस|पैसे|पैसा|रुपये|डेबिट|क्रेडिट|नेट ?बैंकिंग|मोबाइल|नॉमिनी|आधार|पैन|ऐप|पेंशन|बीमा|निवेश|ट्रांसफर|लेनदेन|लेन-देन|धोखाधड़ी|ग्राहक|कस्टमर|डिपॉजिट|आवेदन|दस्तावेज़|न्यूनतम|निकाल|टीडीएस|फॉरेक्स|ओटीपी)")


def clearly_off_topic(text: str) -> bool:
    """Market tips, forecasts, other banks, chit-chat: refused even when the search finds a matching word."""
    return bool(NOT_BANKING_RX.search(text) and not OWN_PRODUCT_RX.search(text))


HANDOFF_RX = R(r"\b(talk|speak|chat|connect)\w* (to|with|me to|me with) (an? |the |some |your )?(real |live )?"
               r"(human|person|people|agent|executive|representative|someone|somebody|staff|customer care|support team)\b|"
               r"\b(human|live) (agent|support|help)\b|\b(customer care|helpline|support) (ka |ki )?(number|no\.?|contact)\b|"
               r"(कस्टमर केयर|हेल्पलाइन|ग्राहक सेवा) (का |की )?(नंबर|नम्बर)|"
               r"\b(contact|call|reach|email)\w* (the bank'?s? |your |the )?(customer care|customer service|support|helpline|bank)\b|"
               r"\b(insaan|insan|agent|executive|customer care|kisi|aadmi)\s+se\s+baat\b|"
               r"(व्यक्ति|इंसान|एजेंट|कस्टमर केयर|ग्राहक सेवा|किसी)\s+से\s+बात|ग्राहक सेवा (नंबर|नम्बर)")


def classify(text: str) -> Intent:
    if HANDOFF_RX.search(text):
        return Intent.HANDOFF
    if clearly_off_topic(text):
        return Intent.OUT_OF_SCOPE
    asking = bool(HOWTO_RX.search(text) or GENERAL_Q_RX.search(text))
    # "...if it is lost" describes a case, it doesn't report one
    incident = bool(INCIDENT_RX.search(re.sub(r"\b(if|agar|अगर)\b[^,.?।]*", " ", text, flags=re.I)))
    for intent, rx in RULES:
        if not rx.search(text):
            continue
        if intent == Intent.TRANSACTION and asking and not DO_IT_RX.search(text):
            continue                       # "How do I block my card?" wants the steps
        if intent == Intent.PROBLEM and not incident and asking:
            continue                       # "How do I raise a complaint?", "Is TDS deducted?"
        return intent
    if incident:
        return Intent.PROBLEM
    if not BANKING_HINTS.search(text):
        return Intent.OUT_OF_SCOPE
    return Intent.INFO


T = {
    "handoff": {
        "en": "You can reach a person at the bank through these official channels. Please never share your OTP, PIN, CVV or password with anyone, including bank staff:",
        "hinglish": "Bank mein kisi se baat karne ke liye yeh official tarike hain. Apna OTP, PIN, CVV ya password kisi ko na batayein, bank staff ko bhi nahi:",
        "hi": "बैंक में किसी व्यक्ति से बात करने के ये आधिकारिक तरीके हैं। अपना OTP, PIN, CVV या पासवर्ड किसी को न बताएँ, बैंक कर्मचारियों को भी नहीं:",
    },
    "lead": {
        "en": "Here's what I found on the bank's website:",
        "hinglish": "Bank ki website par yeh jaankari mili:",
        "hi": "बैंक की वेबसाइट पर यह जानकारी मिली:",
    },
    "not_found": {
        "en": "I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.",
        "hinglish": "Mujhe iska pakka jawab bank ki website par nahi mila, isliye main andaza nahi lagaunga. Neeche diye pages dekhein ya customer care se sampark karein.",
        "hi": "मुझे इसका भरोसेमंद जवाब बैंक की वेबसाइट पर नहीं मिला, इसलिए मैं अनुमान नहीं लगाऊँगा। नीचे दिए पेज देखें या ग्राहक सेवा से संपर्क करें।",
    },
    Intent.ACCOUNT: {
        "en": "I can't see your account details here, and you should never share them in chat. Please check this securely in net banking or the bank's mobile app, or call customer care.",
        "hinglish": "Main yahan aapke account ki details nahi dekh sakta, aur chat mein yeh share na karein. Kripya net banking ya bank ke mobile app mein surakshit tarike se dekhein, ya customer care ko call karein.",
        "hi": "मैं यहाँ आपके खाते की जानकारी नहीं देख सकता, और चैट में इसे साझा न करें। कृपया नेट बैंकिंग या बैंक के मोबाइल ऐप में सुरक्षित रूप से देखें, या ग्राहक सेवा को कॉल करें।",
    },
    Intent.TRANSACTION: {
        "en": "I can't carry out transactions or change anything on your account. Please use the bank's official secure channels for this. Here are the steps from the website:",
        "hinglish": "Main transactions nahi kar sakta aur aapke account mein kuch badal nahi sakta. Iske liye bank ke official secure channels use karein. Website par diye steps yeh hain:",
        "hi": "मैं लेन-देन नहीं कर सकता और आपके खाते में कुछ नहीं बदल सकता। इसके लिए बैंक के आधिकारिक सुरक्षित माध्यमों का उपयोग करें। वेबसाइट पर दिए चरण:",
    },
    Intent.PROBLEM: {
        "en": "Sorry you're facing this. Here's what the website says, and if it doesn't solve it, please contact customer care or raise a complaint:",
        "hinglish": "Aapko pareshani ke liye khed hai. Website par yeh jaankari hai. Agar isse hal na ho to customer care se sampark karein ya shikayat darj karein:",
        "hi": "असुविधा के लिए खेद है। वेबसाइट पर यह जानकारी है। अगर इससे हल न हो तो ग्राहक सेवा से संपर्क करें या शिकायत दर्ज करें:",
    },
    Intent.ADVICE: {
        "en": "I can share general information to help you compare, but not personal financial advice. For a recommendation, please speak to a bank advisor or visit a branch.",
        "hinglish": "Main tulna ke liye general jaankari de sakta hoon, personal financial salah nahi. Sahi salah ke liye bank advisor se baat karein ya branch jayein.",
        "hi": "मैं तुलना के लिए सामान्य जानकारी दे सकता हूँ, व्यक्तिगत वित्तीय सलाह नहीं। सलाह के लिए बैंक सलाहकार से बात करें या शाखा जाएँ।",
    },
    "clarify_advice": {
        "en": "To narrow it down, it helps to know your age group, the balance you usually keep, and what matters most to you (interest, low charges, or digital banking).",
        "hinglish": "Behtar options ke liye bataiye: aapki umar, aap aam taur par kitna balance rakhte hain, aur aapke liye kya zaroori hai (byaj, kam charges ya digital banking).",
        "hi": "बेहतर विकल्प बताने के लिए अपनी उम्र, आप आमतौर पर कितना बैलेंस रखते हैं, और आपके लिए क्या ज़रूरी है (ब्याज, कम शुल्क या डिजिटल बैंकिंग) बताएँ।",
    },
    Intent.GREETING: {
        "en": "Hello! I can answer questions about the bank's accounts, deposits, cards, loans and charges using its official website. What would you like to know?",
        "hinglish": "Namaste! Main bank ke accounts, deposits, cards, loans aur charges ke baare mein official website se jawab de sakta hoon. Aap kya jaanna chahenge?",
        "hi": "नमस्ते! मैं बैंक की आधिकारिक वेबसाइट से खातों, जमा, कार्ड, ऋण और शुल्क के बारे में जवाब दे सकता हूँ। आप क्या जानना चाहेंगे?",
    },
    Intent.OUT_OF_SCOPE: {
        "en": "I can only help with questions about the bank's products and services. Try asking about accounts, deposits, cards, loans or charges.",
        "hinglish": "Main sirf bank ke products aur services ke sawaalon mein madad kar sakta hoon. Accounts, deposits, cards, loans ya charges ke baare mein poochiye.",
        "hi": "मैं केवल बैंक के उत्पादों और सेवाओं से जुड़े सवालों में मदद कर सकता हूँ। खाते, जमा, कार्ड, ऋण या शुल्क के बारे में पूछें।",
    },
    "page": {"en": "Page with this information", "hinglish": "Yeh jaankari is page par hai", "hi": "यह जानकारी इस पेज पर है"},
    "expired": {
        "en": "Note: \"{what}\" was valid only until {date}, which has passed. Please check the latest page or contact the bank before you rely on it.",
        "hinglish": "Dhyan dein: \"{what}\" sirf {date} tak valid tha, jo beet chuka hai. Bharosa karne se pehle latest page dekhein ya bank se sampark karein.",
        "hi": "ध्यान दें: \"{what}\" केवल {date} तक मान्य था, जो बीत चुका है। भरोसा करने से पहले नवीनतम पेज देखें या बैंक से संपर्क करें।",
    },
    "dated": {
        "en": "Note: \"{what}\" is dated {date} on the website and may be out of date. Please check the latest page.",
        "hinglish": "Dhyan dein: website par \"{what}\" {date} ki jaankari hai aur purani ho sakti hai. Kripya latest page dekhein.",
        "hi": "ध्यान दें: वेबसाइट पर \"{what}\" {date} की जानकारी है और पुरानी हो सकती है। कृपया नवीनतम पेज देखें।",
    },
    "conflict": {
        "en": "Note: the website shows different values for this on different pages. Please confirm on the most recent page before you decide.",
        "hinglish": "Dhyan dein: website ke alag-alag pages par iske alag values hain. Faisla lene se pehle latest page par confirm karein.",
        "hi": "ध्यान दें: वेबसाइट के अलग-अलग पेजों पर इसकी अलग-अलग जानकारी है। निर्णय से पहले नवीनतम पेज पर पुष्टि करें।",
    },
    "partial": {
        "en": "I found related information, but it may not fully answer your question. Please confirm on the linked page.",
        "hinglish": "Mujhe judi hui jaankari mili hai, par shayad yeh poora jawab na ho. Linked page par confirm karein.",
        "hi": "मुझे संबंधित जानकारी मिली है, लेकिन शायद यह पूरा जवाब न हो। लिंक किए गए पेज पर पुष्टि करें।",
    },
}


def t(key, lang: str) -> str:
    return T[key].get(lang) or T[key]["en"]
