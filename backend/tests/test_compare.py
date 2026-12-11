from saathi.answer.compare import compare_targets, rows_to_table
from saathi.answer.engine import AnswerEngine


def test_targets_from_named_products_and_free_text():
    assert compare_targets("Compare savings account and FD") == ["savings account", "fixed deposit"]
    assert compare_targets("FD aur bachat khata mein kya antar hai?") == ["fixed deposit", "savings account"]
    assert compare_targets("Everyday card vs Rewards Plus card") == ["Everyday card", "Rewards Plus card"]


def test_rows_to_table_keeps_headers_values_and_sources():
    body = ("Here's what I found:\n- Some sentence. [1]\n"
            "- Feature: Joining fee | Everyday Card: ₹499 | Rewards Plus Card: ₹2,999 [2]\n"
            "- Feature: Annual fee | Everyday Card: ₹499 | Rewards Plus Card: ₹2,999 [2]")
    t = rows_to_table(body)
    assert t.columns == ["Feature", "Everyday Card", "Rewards Plus Card"]
    assert t.rows[1] == ["Annual fee", "₹499", "₹2,999"] and t.cites == [2, 2]
    assert rows_to_table("- Only: one | row: here [1]") is None  # a single row is not a table


def test_cross_page_comparison_table(settings, db, demo_store):
    a = AnswerEngine(settings, db, demo_store).answer("s", "Compare savings account and FD")
    t = a.table
    assert t["columns"] == ["Feature", "Savings Account", "Fixed Deposit"] and t["cite_by"] == "column"
    rows = {r[0]: r[1:] for r in t["rows"]}
    assert rows["Interest rate"] == ["3.50% to 6.00% (varies)", "4.50% to 8.00% (varies)"]
    assert rows["Minimum deposit"][0] == "Not stated on the website"  # never filled in by guessing
    assert [c.title for c in a.citations] == ["Savings Account", "Fixed Deposit"]
    assert "3.50%" in a.text and "[2]" in a.text  # text version for clients without tables


def test_same_page_table(settings, db, demo_store):
    a = AnswerEngine(settings, db, demo_store).answer("s", "difference between the credit cards")
    assert a.table["columns"] == ["Feature", "Everyday Card", "Rewards Plus Card"]
    assert ["Annual fee", "₹499", "₹2,999"] in a.table["rows"]


def test_suitable_question_offers_options_from_the_site(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("s1", "Which account is suitable for me?")
    labels = [o["label"] for o in a.clarify["options"]]
    assert a.outcome == "clarify" and not a.citations  # no product named yet: just ask
    assert set(labels) == {"Basic savings account", "Savings account", "Current account"}  # the site's accounts
    b = e.answer("s2", a.clarify["options"][labels.index("Savings account")]["message"])
    assert any("balance" in o["message"] or "interest" in o["message"] for o in b.clarify["options"])
    assert "not personal financial advice" in b.text  # still no recommendation


def test_vague_question_gets_product_options_in_users_language(settings, db, demo_store):
    a = AnswerEngine(settings, db, demo_store).answer("s", "interest rate kya hai?")
    msgs = [o["message"] for o in a.clarify["options"]]
    assert "home loan ka interest rate kya hai?" in msgs and a.outcome == "answered"


def test_specific_question_is_not_interrupted(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    assert e.answer("s", "What are the FD interest rates?").clarify is None
    e.answer("s2", "What are the FD interest rates?")
    assert e.answer("s2", "and for senior citizens?").clarify is None  # follow-up keeps its topic
