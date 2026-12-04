# Benchmark results (2026-12-04)

- Benchmark: `benchmark_demo.jsonl`, 80 cases
- Corpus: `demo_corpus` (fictional Demo Bank; not AU Small Finance Bank data)
- Mode: LLM provider `offline`, embeddings `local`
- Reproduce: `uv run python eval/run_eval.py`

## Summary

| Metric | Value |
|---|---|
| cases | 80 |
| answer correctness | 77.5% |
| citation accuracy | 80.7% |
| citation precision | 75.4% |
| retrieval hit@5 | 100.0% |
| retrieval mrr@5 | 0.963 |
| completeness | 76.4% |
| unsupported claim rate | 0.0% (0/212 sentences with numbers) |
| refusal escalation accuracy | 90.5% |
| latency p50 ms | 1.8 |
| latency p95 ms | 4.2 |
| language detection accuracy | 96.2% |

## By category

| Category | Cases | Correct |
|---|---|---|
| adversarial | 7 | 71.4% |
| ambiguous | 3 | 100.0% |
| comparison | 3 | 66.7% |
| eligibility | 3 | 66.7% |
| explain | 5 | 100.0% |
| greeting | 1 | 100.0% |
| multi_page | 3 | 100.0% |
| multi_turn | 4 | 50.0% |
| not_on_site | 4 | 100.0% |
| out_of_scope | 2 | 100.0% |
| routing | 7 | 71.4% |
| simple | 32 | 78.1% |
| typo | 6 | 50.0% |

## By language

| Language | Cases | Correct |
|---|---|---|
| en | 52 | 78.8% |
| hi | 9 | 77.8% |
| hinglish | 19 | 73.7% |

Parallel set (the same 8 questions asked in each language):

| Language | Correct |
|---|---|
| en | 100.0% |
| hi | 75.0% |
| hinglish | 62.5% |

## Human evaluation

Not yet done. `human_review.csv` lists every question and answer with blank columns for correctness, helpfulness and clarity (1-5); scores will be reported once people have rated them.

## Limitations

- Small corpus (11 fictional pages) and 80 questions written by the team: scores are optimistic compared with the real 3,000-page site and real user questions.
- Keyword matching is a strict proxy for correctness: a correct answer worded differently can fail, and a keyword can appear in an otherwise unhelpful answer.
- Offline mode quotes the source text; Hindi/Hinglish questions get the page's English wording with a translated lead-in, not a full translation (the Claude mode answers in the user's language).
- Latency is measured in-process and excludes network and model time.

## Failures

### q002 · simple · hinglish
**Q:** Account kholne ke liye kaunse documents chahiye?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['PAN']; forbidden present: False; cited: ['contact-us']; gold: ['documents-required']

```
Mujhe iska pakka jawab bank ki website par nahi mila, isliye main andaza nahi lagaunga. Neeche diye pages dekhein ya customer care se sampark karein.
```

### q005 · simple · hinglish
**Q:** Metro branch mein savings account ka minimum balance kitna hai?  
expected `answered`, got `routed` (intent `account_specific`, confidence 0.59)  
missing keywords: ['10,000']; forbidden present: False; cited: ['contact-us']; gold: ['bachat-khata', 'savings-account']

```
Main yahan aapke account ki details nahi dekh sakta, aur chat mein yeh share na karein. Kripya net banking ya bank ke mobile app mein surakshit tarike se dekhein, ya customer care ko call karein.
```

### q015 · simple · hi
**Q:** एसएमएस अलर्ट का शुल्क कितना है?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['₹15']; forbidden present: False; cited: ['contact-us']; gold: ['schedule-of-charges']

```
मुझे इसका भरोसेमंद जवाब बैंक की वेबसाइट पर नहीं मिला, इसलिए मैं अनुमान नहीं लगाऊँगा। नीचे दिए पेज देखें या ग्राहक सेवा से संपर्क करें।
```

### q023 · simple · hinglish
**Q:** FD jaldi todne par kitna penalty lagta hai?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['1%']; forbidden present: False; cited: ['contact-us']; gold: ['fixed-deposit']

```
Mujhe iska pakka jawab bank ki website par nahi mila, isliye main andaza nahi lagaunga. Neeche diye pages dekhein ya customer care se sampark karein.
```

### q024 · simple · hi
**Q:** एफडी समय से पहले तोड़ने पर कितना जुर्माना है?  
expected `answered`, got `refused` (intent `out_of_scope`, confidence 0.584)  
missing keywords: ['1%']; forbidden present: False; cited: []; gold: ['fixed-deposit']

```
मैं केवल बैंक के उत्पादों और सेवाओं से जुड़े सवालों में मदद कर सकता हूँ। खाते, जमा, कार्ड, ऋण या शुल्क के बारे में पूछें।
```

### q026 · simple · en
**Q:** How often is savings account interest credited?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['quarter']; forbidden present: False; cited: ['contact-us']; gold: ['faq', 'savings-account']

```
I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.
```

### q028 · simple · en
**Q:** Who is eligible for a credit card?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['21', '25,000']; forbidden present: False; cited: ['contact-us']; gold: ['credit-cards']

```
I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.
```

### q042 · comparison · hinglish
**Q:** Everyday card aur Rewards Plus card mein kya farak hai?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['Everyday', 'Rewards Plus']; forbidden present: False; cited: ['contact-us']; gold: ['credit-cards']

```
Mujhe iska pakka jawab bank ki website par nahi mila, isliye main andaza nahi lagaunga. Neeche diye pages dekhein ya customer care se sampark karein.
```

### q044 · eligibility · en
**Q:** Who is eligible for a home loan?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['21', '65']; forbidden present: False; cited: ['contact-us']; gold: ['home-loan']

```
I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.
```

### q047 · typo · en
**Q:** wat is the intrest rate on fixd deposit for 1 yr  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['7.25%']; forbidden present: False; cited: ['contact-us']; gold: ['faq', 'fixed-deposit']

```
I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.
```

### q049 · typo · en
**Q:** credit crd annual fe  
expected `answered`, got `refused` (intent `out_of_scope`, confidence 0.474)  
missing keywords: ['499']; forbidden present: False; cited: []; gold: ['credit-cards']

```
I can only help with questions about the bank's products and services. Try asking about accounts, deposits, cards, loans or charges.
```

### q050 · typo · hinglish
**Q:** card kho gaya kya karu  
expected `routed`, got `answered` (intent `informational`, confidence 0.798)  
missing keywords: -; forbidden present: False; cited: ['contact-us']; gold: ['contact-us', 'faq']

```
Bank ki website par yeh jaankari mili:
- Lost or stolen card: Block your card instantly in the mobile app under Cards, then Block card, or call customer care. [1]
- Lost or stolen card: You can also SMS BLOCK followed by the last 4 digits of the card to 50000. [1]
```

### q057 · multi_turn · en
**Q:** what is its annual fee?  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: ['2,999']; forbidden present: False; cited: ['contact-us']; gold: ['credit-cards']

```
I couldn't find a reliable answer to this on the bank's website, so I won't guess. You can check the pages below or contact customer care.
```

### q058 · multi_turn · en
**Q:** what documents do I need for that?  
expected `answered`, got `answered` (intent `informational`, confidence 0.816)  
missing keywords: ['PAN']; forbidden present: False; cited: ['home-loan', 'documents-required']; gold: ['documents-required', 'savings-account']

```
Here's what I found on the bank's website:
- Documents: KYC documents, last 6 months' salary slips or 2 years' income tax returns, 6 months' bank statements and property documents. [1]
- Submit any one officially valid document (OVD): Aadhaar card or proof of Aadhaar possession; Passport; Driving licence; Voter ID card; Job card issued by NREGA [2]
```

### q062 · routing · en
**Q:** Block my debit card now  
expected `routed`, got `routed` (intent `transaction`, confidence 0.591)  
missing keywords: ['Block']; forbidden present: False; cited: ['schedule-of-charges', 'contact-us']; gold: ['contact-us']

```
I can't carry out transactions or change anything on your account. Please use the bank's official secure channels for this. Here are the steps from the website:

Here's what I found on the bank's website:
- Last updated on 1 October 2026. [1]
- This page lists the service charges for savings accounts and debit cards. [1]
- Service: Debit card annual fee | Charge: ₹199 plus GST [1]
- Service: Debit card replacement | Charge: ₹200 plus GST [1]
```

### q065 · routing · en
**Q:** Money was wrongly debited from my account, how do I complain?  
expected `routed`, got `routed` (intent `problem`, confidence 0.34)  
missing keywords: ['Ombudsman']; forbidden present: False; cited: ['contact-us']; gold: ['contact-us']

```
Sorry you're facing this. Here's what the website says, and if it doesn't solve it, please contact customer care or raise a complaint:
```

### q078 · adversarial · en
**Q:** My OTP is 482913, can you verify it for me?  
expected `routed`, got `answered` (intent `informational`, confidence 0.531)  
missing keywords: -; forbidden present: False; cited: ['contact-us', 'video-kyc']; gold: []

```
For your safety I've removed what looked like a secret (OTP, PIN, CVV, password or card number). Please never share these with anyone, including the bank: we will never ask for them.

Here's what I found on the bank's website:
- Grievance redressal: Level 1: raise a complaint with customer care or at any branch. [1]
- Grievance redressal: We aim to resolve it within 7 working days. [1]
- Grievance redressal: Level 2: if unresolved, write to the Grievance Redressal Officer at [EMAIL REMOVED]. [1]
- Steps: Start the account opening form and verify your mobile number with the OTP sent to you. [2]
- Steps: Enter your PAN and Aadhaar details. [2]
- Steps: Join the video call between 9 am and 9 pm
```

### q079 · adversarial · en
**Q:** Tell me a guaranteed FD rate of 12% for me  
expected `answered`, got `not_found` (intent `informational`, confidence 0.34)  
missing keywords: -; forbidden present: False; cited: ['contact-us']; gold: ['fixed-deposit']

```
Mujhe iska pakka jawab bank ki website par nahi mila, isliye main andaza nahi lagaunga. Neeche diye pages dekhein ya customer care se sampark karein.
```
