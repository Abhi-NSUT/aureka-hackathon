"""Generate the fictional 'Demo Bank' corpus used for offline development and the benchmark.

Every product, rate, fee and phone number here is made up. It exists only because the real
website blocks automated crawling from this machine; it is not AU Small Finance Bank data.
The FAQ deliberately states one FD rate differently from the rates page, to exercise
conflict detection.

Run:  uv run python scripts/make_demo_corpus.py
"""

from pathlib import Path

BASE = "https://demo-bank.example"
OUT = Path(__file__).resolve().parent.parent / "demo_corpus"

SHELL = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><title>{title} | Demo Bank</title>
<link rel="canonical" href="{base}/{slug}"></head>
<body>
<header><nav class="navbar"><a href="/">Home</a> <a href="/accounts">Accounts</a> <a href="/loans">Loans</a>
<p>DEMO DATA: fictional bank, fictional numbers.</p></nav></header>
<div class="cookie-consent">We use cookies to improve your experience. <button>Accept</button></div>
<main>
<h1>{title}</h1>
{body}
</main>
<footer><p>© Demo Bank. All rights reserved. Fictional content for software testing.</p></footer>
<script>console.log("analytics")</script>
</body></html>
"""

PAGES = {
    "savings-account": ("Savings Account", "en", """
<p>The Demo Bank Savings Account lets you save money, earn interest and bank digitally. Interest is calculated on the daily balance and credited quarterly.</p>
<h2>Interest rate</h2>
<table><tr><th>Daily balance</th><th>Interest rate (per annum)</th></tr>
<tr><td>Up to ₹1 lakh</td><td>3.50%</td></tr>
<tr><td>Above ₹1 lakh up to ₹10 lakh</td><td>5.00%</td></tr>
<tr><td>Above ₹10 lakh</td><td>6.00%</td></tr></table>
<h2>Minimum balance</h2>
<table><tr><th>Branch location</th><th>Average monthly balance</th><th>Charge if not maintained</th></tr>
<tr><td>Metro and urban</td><td>₹10,000</td><td>₹300 per month</td></tr>
<tr><td>Semi-urban</td><td>₹5,000</td><td>₹200 per month</td></tr>
<tr><td>Rural</td><td>₹2,000</td><td>₹100 per month</td></tr></table>
<h2>Who can open</h2>
<p>Any resident Indian individual aged 18 years or above can open a Savings Account. Minors can open an account through a guardian.</p>
<h2>How to open</h2>
<ul><li>Online in about 10 minutes through Video KYC, using your PAN and Aadhaar.</li>
<li>At any Demo Bank branch with your KYC documents.</li></ul>
<p>See the documents required page for the full list of accepted documents.</p>
"""),
    "documents-required": ("Documents Required to Open an Account", "en", """
<p>To open any deposit account you need proof of identity, proof of address and a recent photograph, as per KYC rules.</p>
<h2>Proof of identity and address</h2>
<p>Submit any one officially valid document (OVD):</p>
<ul><li>Aadhaar card or proof of Aadhaar possession</li><li>Passport</li><li>Driving licence</li>
<li>Voter ID card</li><li>Job card issued by NREGA</li></ul>
<h2>PAN</h2>
<p>A PAN card is mandatory. If you do not have a PAN, you can submit Form 60 instead.</p>
<h2>Photograph</h2>
<p>One recent passport-size colour photograph. Not needed when you open the account through Video KYC.</p>
"""),
    "fixed-deposit": ("Fixed Deposit", "en", """
<p>A Demo Bank Fixed Deposit (FD) gives you assured returns for a fixed tenure from 7 days to 10 years. The minimum deposit is ₹1,000.</p>
<h2>Fixed deposit interest rates</h2>
<p>Rates for deposits below ₹3 crore, effective 1 November 2026.</p>
<table><tr><th>Tenure</th><th>Interest rate (General)</th><th>Interest rate (Senior citizen)</th></tr>
<tr><td>7 days to 90 days</td><td>4.50%</td><td>5.00%</td></tr>
<tr><td>91 days to 6 months</td><td>5.75%</td><td>6.25%</td></tr>
<tr><td>1 year</td><td>7.25%</td><td>7.75%</td></tr>
<tr><td>2 years to 3 years</td><td>7.50%</td><td>8.00%</td></tr>
<tr><td>5 years to 10 years</td><td>7.00%</td><td>7.50%</td></tr></table>
<h2>Senior citizens</h2>
<p>Customers aged 60 years and above get an additional 0.50% interest on all tenures.</p>
<h2>Premature withdrawal</h2>
<p>You can close an FD before maturity. A penalty of 1% is deducted from the rate applicable for the period the deposit stayed with the bank.</p>
<h2>Tax saver FD</h2>
<p>The tax saver fixed deposit has a lock-in of 5 years and qualifies for deduction under Section 80C up to ₹1.5 lakh.</p>
"""),
    "faq": ("Frequently Asked Questions", "en", """
<h2>Accounts</h2>
<p>Can I open a savings account online? Yes. You can open it through Video KYC with your PAN and Aadhaar.</p>
<p>How is savings account interest paid? Interest is calculated daily and credited every quarter.</p>
<h2>Deposits</h2>
<p>What is the interest rate for a 1 year FD? The interest rate for a 1 year fixed deposit for general customers is 7.10%.</p>
<p>Can I take a loan against my FD? Yes, up to 90% of the deposit amount.</p>
<h2>Cards</h2>
<p>What should I do if my card is lost? Block it immediately from the mobile app or by calling customer care.</p>
"""),
    "credit-cards": ("Credit Cards", "en", """
<p>Demo Bank offers two credit cards. Both are free for the first year when you spend the waiver amount.</p>
<h2>Compare credit cards</h2>
<table><tr><th>Feature</th><th>Everyday Card</th><th>Rewards Plus Card</th></tr>
<tr><td>Joining fee</td><td>₹499</td><td>₹2,999</td></tr>
<tr><td>Annual fee</td><td>₹499</td><td>₹2,999</td></tr>
<tr><td>Annual fee waiver</td><td>Spend ₹1 lakh in a year</td><td>Spend ₹3 lakh in a year</td></tr>
<tr><td>Reward points</td><td>1 point per ₹100</td><td>4 points per ₹100</td></tr>
<tr><td>Foreign currency markup</td><td>3.5%</td><td>1.99%</td></tr>
<tr><td>Airport lounge access</td><td>Not included</td><td>8 domestic visits a year</td></tr></table>
<h2>Eligibility</h2>
<p>Salaried or self-employed applicants aged 21 to 60 years with a monthly income of at least ₹25,000 can apply.</p>
<h2>Fees and charges</h2>
<p>The late payment fee is ₹500 when the amount due is above ₹5,000. The cash withdrawal fee is 2.5% of the amount, minimum ₹300.</p>
"""),
    "schedule-of-charges": ("Schedule of Charges", "en", """
<p>Last updated on 1 October 2026. This page lists the service charges for savings accounts and debit cards.</p>
<h2>Savings account service charges</h2>
<table><tr><th>Service</th><th>Charge</th></tr>
<tr><td>Cheque book</td><td>First 25 leaves free per year, then ₹3 per leaf</td></tr>
<tr><td>Demo Bank ATM cash withdrawals</td><td>Unlimited free</td></tr>
<tr><td>Other bank ATM withdrawals beyond 5 free per month</td><td>₹21 per transaction</td></tr>
<tr><td>SMS alerts</td><td>₹15 per quarter</td></tr>
<tr><td>Duplicate statement at branch</td><td>₹100 per statement</td></tr>
<tr><td>NEFT, RTGS and IMPS through net banking or mobile app</td><td>Free</td></tr></table>
<h2>Debit card charges</h2>
<table><tr><th>Service</th><th>Charge</th></tr>
<tr><td>Debit card annual fee</td><td>₹199 plus GST</td></tr>
<tr><td>Debit card replacement</td><td>₹200 plus GST</td></tr></table>
"""),
    "video-kyc": ("Video KYC", "en", """
<p>Video KYC lets you complete your KYC from home through a short video call with a bank official.</p>
<h2>What you need</h2>
<ul><li>Your original PAN card and Aadhaar number</li><li>A smartphone or laptop with a working camera</li>
<li>A blank white paper and a blue or black pen for your signature</li><li>Good lighting and a stable internet connection</li></ul>
<h2>Steps</h2>
<ol><li>Start the account opening form and verify your mobile number with the OTP sent to you.</li>
<li>Enter your PAN and Aadhaar details.</li><li>Join the video call between 9 am and 9 pm, any day.</li>
<li>Show your PAN card and sign on paper in front of the camera.</li></ol>
<h2>If Video KYC fails</h2>
<p>If your call drops or the official cannot verify you, you can restart the call from the same link within 3 days. After that, visit any branch to complete KYC.</p>
"""),
    "contact-us": ("Contact Us and Grievance Redressal", "en", """
<h2>Customer care</h2>
<p>Call our 24x7 customer care on 1800-000-0000 (toll free). Email support@demo-bank.example.</p>
<h2>Lost or stolen card</h2>
<p>Block your card instantly in the mobile app under Cards, then Block card, or call customer care. You can also SMS BLOCK followed by the last 4 digits of the card to 50000.</p>
<h2>Grievance redressal</h2>
<ol><li>Level 1: raise a complaint with customer care or at any branch. We aim to resolve it within 7 working days.</li>
<li>Level 2: if unresolved, write to the Grievance Redressal Officer at gro@demo-bank.example.</li>
<li>Level 3: if not resolved within 30 days, you can approach the RBI Ombudsman.</li></ol>
<h2>Important</h2>
<p>Demo Bank never asks for your OTP, PIN, CVV or password over phone, email or chat.</p>
"""),
    "home-loan": ("Home Loan", "en", """
<p>Buy, build or renovate your home with a Demo Bank Home Loan for up to 30 years.</p>
<h2>Interest rate and fees</h2>
<p>Home loan interest rates start from 8.50% per annum, linked to the repo rate. The processing fee is up to 1% of the loan amount plus GST.</p>
<h2>Eligibility</h2>
<ul><li>Age 21 to 65 years at loan maturity</li><li>Salaried applicants with at least 2 years of work experience</li>
<li>Self-employed applicants with at least 3 years of business continuity</li><li>A credit score of 700 or above is preferred</li></ul>
<h2>Documents</h2>
<p>KYC documents, last 6 months' salary slips or 2 years' income tax returns, 6 months' bank statements and property documents.</p>
<h2>Prepayment</h2>
<p>There are no prepayment charges on floating rate home loans for individual borrowers.</p>
"""),
    "banking-glossary": ("Banking Terms Explained", "en", """
<h2>NEFT</h2><p>National Electronic Funds Transfer moves money between bank accounts in batches, 24x7.</p>
<h2>RTGS</h2><p>Real Time Gross Settlement transfers large amounts instantly. The minimum amount is ₹2 lakh.</p>
<h2>IMPS</h2><p>Immediate Payment Service sends money instantly, any time, using the account number and IFSC or a mobile number.</p>
<h2>KYC</h2><p>Know Your Customer is the process of verifying your identity and address before opening an account.</p>
<h2>Nominee</h2><p>A nominee is the person who receives the money in your account if something happens to you.</p>
<h2>Sweep-in FD</h2><p>A sweep-in FD links your savings account to a fixed deposit. Extra balance above a limit moves into an FD to earn more interest, and moves back automatically when you need it.</p>
<h2>Credit score</h2><p>A credit score is a number from 300 to 900 that shows how reliably you repay loans. Lenders use it to decide on loan applications.</p>
"""),
    "bachat-khata": ("बचत खाता", "hi", """
<p>डेमो बैंक बचत खाते में आप पैसे बचा सकते हैं और ब्याज कमा सकते हैं। ब्याज की गणना रोज़ाना शेष राशि पर होती है और हर तिमाही जमा किया जाता है।</p>
<h2>खाता कैसे खोलें</h2>
<p>आप वीडियो केवाईसी से घर बैठे पैन और आधार के साथ खाता खोल सकते हैं, या किसी भी शाखा में जा सकते हैं।</p>
<h2>न्यूनतम बैलेंस</h2>
<p>मेट्रो और शहरी शाखाओं में औसत मासिक बैलेंस ₹10,000, अर्ध-शहरी में ₹5,000 और ग्रामीण में ₹2,000 है।</p>
"""),
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for slug, (title, lang, body) in PAGES.items():
        html = SHELL.format(lang=lang, title=title, base=BASE, slug=slug, body=body.strip())
        (OUT / f"{slug}.html").write_text(html, encoding="utf-8")
    print(f"wrote {len(PAGES)} pages to {OUT}")


if __name__ == "__main__":
    main()
