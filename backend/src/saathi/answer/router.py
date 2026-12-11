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
    OUT_OF_SCOPE = "out_of_scope"


R = lambda p: re.compile(p, re.I)  # noqa: E731

RULES: list[tuple[Intent, re.Pattern]] = [
    (Intent.ACCOUNT, R(r"\b(my|mera|meri|mere|mujhe mera)\b.{0,25}\b(balance|statement|transactions?|account number|emi due|due amount|credit limit|reward points|cibil|loan status|application status|kyc status)\b|"
                       r"\b(statement)\b.{0,15}\b(bhej|send|batao|show|dikhao)|मेरा.{0,15}(बैलेंस|स्टेटमेंट)")),
    (Intent.TRANSACTION, R(r"\b(block|unblock|freeze|activate|deactivate|cancel|close|transfer|send|pay|withdraw|update|change|reset|increase)\b.{0,25}\b(my|mera|meri|mere)\b|"
                           r"\b(transfer|send|bhej(o|na|do)?)\b.{0,20}(₹|rs\.?|rupees?|\d)|"
                           r"\b(card|account|khata)\b.{0,15}\b(band kar(o|do|na)|block kar(o|do))\b|"
                           r"\b(do it for me|kar do|kar dijiye|karwa do)\b")),
    (Intent.PROBLEM, R(r"\b(lost|stolen|kho gaya|kho gayi|chori ho|unable|not able|can'?t|cannot|failed|failing|stuck|not working|error|issue|problem|complaint|complain|fraud|unauthori[sz]ed|wrong(ly)? debited|deducted|not received|nahi ho raha|nahi ho rahi|nahi hua|nahi aaya|atak|dikkat|pareshani|shikayat)\b|"
                       r"(शिकायत|समस्या|नहीं हो रहा)")),
    (Intent.ADVICE, R(r"\b(suitable for me|best for me|right for me|should i|recommend|which (one )?(is )?(better|best) for me|where (should|to) i invest|mere liye (kaun|kaunsa|konsa|best|sahi)|mujhe kaunsa|kya lena chahiye|invest kar(u|un|na))\b|"
                      r"(मेरे लिए|मुझे).{0,20}(कौन ?सा|कौनसी|कौन सी).{0,20}(सही|अच्छा|बेहतर|लेना)|(कौन ?सा|कौन सी).{0,25}(सही|बेहतर) (है|रहेगा|रहेगी)")),
    (Intent.GREETING, R(r"^\s*(hi|hello|hey|namaste|namaskar|hii+|good (morning|afternoon|evening)|नमस्ते|नमस्कार|thanks?|thank you|shukriya|dhanyavad|धन्यवाद)[\s!.?।]*$")),
]

BANKING_HINTS = R(r"\b(credit|debit|crd|cards?|fees?|annual|bank|banking|accounts?|khata|deposits?|fd|rd|loans?|kyc|interest|byaj|rates?|charges?|balance|atm|neft|rtgs|imps|upi|cheque|branch|ifsc|emi|savings?|insurance|locker|nominee|statement|pension|senior|tax|documents?|eligib\w*|apply|open|ombudsman|grievance|otp|pin|cvv|net ?banking|app|beneficiar\w*|limits?|transfers?|mutual funds?|sip|nri|demat|password)\b|"
                    r"(खाता|ब्याज|बैंक|ऋण|लोन|कार्ड|जमा|शुल्क|बचत|शाखा|एफडी|जुर्माना|फीस|केवाईसी|शिकायत|बैलेंस|एसएमएस|आरडी|यूपीआई|अकाउंट|लाभार्थी|लॉकर|ईएमआई|सीमा)")


def classify(text: str) -> Intent:
    for intent, rx in RULES:
        if rx.search(text):
            return intent
    if not BANKING_HINTS.search(text):
        return Intent.OUT_OF_SCOPE
    return Intent.INFO


T = {
    "lead": {
        "en": "Here's what I found on the bank's website:",
        "hinglish": "Bank ki website par yeh jaankari mili:",
        "hi": "बैंक की वेबसाइट पर यह जानकारी मिली:",
    },
    "moderated": {
        "en": "I can only help with questions about the bank's products and services. Please rephrase your question.",
        "hinglish": "Main sirf bank ke products aur services ke baare mein madad kar sakta hoon. Kripya apna sawaal dobara likhein.",
        "hi": "मैं केवल बैंक के उत्पादों और सेवाओं से जुड़े सवालों में मदद कर सकता हूँ। कृपया अपना सवाल दोबारा लिखें।",
    },
    "self_harm": {
        "en": "I'm sorry you're going through this. You don't have to face it alone: please call Tele-MANAS, India's free mental health helpline, on 14416 (24x7), or talk to someone you trust.",
        "hinglish": "Mujhe afsos hai ki aap is mushkil se guzar rahe hain. Aap akele nahi hain: kripya Tele-MANAS, Bharat ki muft mental health helpline, 14416 par call karein (24x7), ya kisi bharosemand vyakti se baat karein.",
        "hi": "मुझे खेद है कि आप इस मुश्किल से गुज़र रहे हैं। आप अकेले नहीं हैं: कृपया भारत की निःशुल्क मानसिक स्वास्थ्य हेल्पलाइन Tele-MANAS पर 14416 (24x7) पर कॉल करें, या किसी भरोसेमंद व्यक्ति से बात करें।",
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
