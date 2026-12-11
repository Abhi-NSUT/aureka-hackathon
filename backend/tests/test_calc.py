import pytest

from saathi.answer import calc
from saathi.answer.engine import AnswerEngine

from .test_api import KEY, client  # noqa: F401  (fixture)


def test_emi_formula_matches_standard_value():
    r = calc.emi(2_000_000, 8.5, 240)
    assert round(r.emi) == 17356 and round(r.total_payment) == round(r.emi * 240)
    assert calc.emi(120_000, 0, 12).emi == 10_000  # zero interest: principal split evenly


def test_fd_compounds_quarterly_and_short_deposits_use_simple_interest():
    assert calc.fd(100_000, 7.25, 12).maturity == pytest.approx(107_449.5, abs=0.01)
    short = calc.fd(100_000, 7.0, 3)
    assert short.compounding == "simple" and short.interest == 1750


@pytest.mark.parametrize("text,kind,amount,rate,months", [
    ("EMI for 20 lakh home loan at 8.5% for 20 years", "emi", 2_000_000, 8.5, 240),
    ("1 lakh FD 1 saal 7.25% par kitna milega?", "fd", 100_000, 7.25, 12),
    ("₹50,000 fixed deposit for 18 months maturity at 7.5%", "fd", 50_000, 7.5, 18),
    ("5 lakh ka personal loan 3 saal emi kitni hogi", "emi", 500_000, None, 36),
    ("मुझे 10 लाख के लोन की EMI बताओ", "emi", 1_000_000, None, None),
])
def test_parse_amount_rate_tenure(text, kind, amount, rate, months):
    assert calc.detect(text) == kind
    r = calc.parse(text, kind)
    assert (r.amount, r.rate, r.months) == (amount, rate, months)


@pytest.mark.parametrize("text", ["What is EMI?", "What is the FD rate for 1 year?", "FD rate for deposits below 3 crore",
                                  "Compare savings account and FD"])
def test_normal_questions_are_not_calculations(text):
    assert calc.detect(text) is None


def test_rupee_grouping():
    assert calc.rupees(2165551.52) == "₹21,65,552" and calc.rupees(999) == "₹999"


def test_calculation_conversation(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("s", "EMI for 20 lakh home loan at 8.5% for 20 years")
    assert a.outcome == "calculated" and "₹17,356" in a.text and "estimate" in a.text
    b = e.answer("s", "and for 15 years?")  # follow-up updates the last calculation
    assert b.calculator["months"] == 180 and b.calculator["amount"] == 2_000_000
    c = e.answer("s", "FD rates for 2 years?")  # a new question, not a change to the EMI
    assert c.calculator is None and c.outcome == "answered"


def test_missing_rate_is_never_filled_in(settings, db, demo_store):
    a = AnswerEngine(settings, db, demo_store).answer("s", "home loan emi calculator")
    assert a.calculator["rate"] is None and a.outcome == "clarify"
    assert a.calculator["rate_hint"] == {"rate": 8.5, "source": 1}  # offered with its source, not applied
    assert a.citations[0].title == "Home Loan"
    fd = AnswerEngine(settings, db, demo_store).answer("s2", "FD calculator")
    assert fd.calculator["rate_hint"] is None  # many FD rates on the site: no single hint


def test_out_of_range_input(settings, db, demo_store):
    a = AnswerEngine(settings, db, demo_store).answer("s", "EMI for 20 lakh at 80% for 20 years")
    assert a.outcome == "clarify" and a.calculator["result"] is None


def test_calc_api(client):  # noqa: F811
    r = client.post("/v1/calc", headers=KEY, json={"type": "fd", "amount": 100000, "rate": 7.25, "months": 12,
                                                   "lang": "hinglish"})
    assert r.status_code == 200 and r.json()["result"]["maturity"] == pytest.approx(107449.5, abs=0.01)
    assert "Maturity par milega" in r.json()["text"]
    assert client.post("/v1/calc", headers=KEY, json={"type": "emi", "amount": 1e5, "rate": 99, "months": 12}).status_code == 422
    assert client.post("/v1/calc", json={"type": "emi", "amount": 1e5, "rate": 9, "months": 12}).status_code == 401
