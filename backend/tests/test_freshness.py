from datetime import date

import pytest

from saathi.answer.engine import AnswerEngine
from saathi.ingest.freshness import scan_page

TODAY = date(2026, 12, 11)


@pytest.mark.parametrize("sentence,kind,found", [
    ("Festive offer: zero processing fee on applications received till 31 March 2024.", "expired", date(2024, 3, 31)),
    ("Apply on or before March 15, 2026.", "expired", date(2026, 3, 15)),
    ("up to 31/12/2025 the old charges apply", "expired", date(2025, 12, 31)),
    ("यह ऑफ़र 31 मार्च 2024 तक मान्य है।", "expired", date(2024, 3, 31)),
    ("Last updated: 15 Jan 2025.", "old", date(2025, 1, 15)),
    ("Interest rates w.e.f. 01-04-2023.", "old", date(2023, 4, 1)),
    ("Rates as on March 2025.", "old", date(2025, 3, 31)),  # month only: end of month
    ("TDS rules for FY 2023-24 apply.", "old_fy", date(2024, 3, 31)),
])
def test_flags_outdated_statements(sentence, kind, found):
    flags = scan_page("u", sentence, TODAY)
    assert [(f.kind, f.when) for f in flags] == [(kind, found)]


@pytest.mark.parametrize("sentence", [
    "Offer valid until 31/01/2027.",                     # still valid
    "Last updated on 1 October 2026.",                   # recent
    "Rates for deposits below ₹3 crore, effective 1 November 2026.",
    "Tenure up to 30 years.",                            # not a date
    "Withdrawals are free until 5 per month.",
    "The bank was founded on 2 May 1999.",               # a date, but no claim of validity
    "Valid till 31/02/2024.",                            # impossible date
    "FY 2025-26 rates.",                                 # current financial year
])
def test_leaves_current_and_undated_text_alone(sentence):
    assert scan_page("u", sentence, TODAY) == []


def test_build_flags_demo_offer_and_answer_warns(settings, db, demo_store):
    flags = db.all("SELECT kind, url FROM stale_flags WHERE status='open'")
    assert ("expired", "https://demo-bank.example/home-loan") in {(f["kind"], f["url"]) for f in flags}
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("s", "What is the home loan processing fee?")
    assert "1%" in a.text and "valid only until 31 March 2024" in a.text
    assert "valid only until" not in e.answer("s2", "Who is eligible for a home loan?").text  # offer not quoted


def test_reviewed_flag_silences_warning_and_survives_rebuild(settings, db, demo_store):
    from saathi.ingest.pipeline import CrawlPipeline

    db.execute("UPDATE stale_flags SET status='reviewed'")
    a = AnswerEngine(settings, db, demo_store).answer("s", "What is the home loan processing fee?")
    assert "valid only until" not in a.text
    vid, _ = CrawlPipeline(settings, db, demo_store).build_version("rebuild")
    assert vid and not db.all("SELECT 1 FROM stale_flags WHERE version_id=? AND status='open'", (vid,))
