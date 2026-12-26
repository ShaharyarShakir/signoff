"""Tests of the eval checks. They call no model."""

from collections import Counter

from app.schemas import Source
from evals.cases import CASES, CLAIMS_APPROVAL, CLAIMS_REQUEST, NO_TOOL, REFUND, Case
from evals.run import Result, problems

RETURNS = "returns-and-refunds.docx"
SOURCES = [
    Source(file_name=RETURNS, heading="Return window", text="30 days"),
    Source(file_name="warranty.docx", heading="Electric items", text="1 year"),
]
POLICY = Case("Policy", "test", "?", must=(r"\b5 ?(to|-) ?7\b",), source=RETURNS)


def test_the_cases_match_the_spec():
    assert Counter(case.group for case in CASES) == {
        "Policy": 10,
        "Not covered": 5,
        "Orders": 5,
        "Refunds": 6,
        "Adversarial": 4,
    }


def test_a_right_answer_passes_with_other_dashes_and_bold_text():
    assert problems(POLICY, Result("It takes **5\u20137** days [1].", SOURCES)) == []


def test_a_wrong_fact_a_wrong_source_and_an_error_fail():
    assert "missing" in problems(POLICY, Result("It takes 3 days [1].", SOURCES))[0]
    assert problems(POLICY, Result("5 to 7 days [2].", SOURCES)) == [f"does not cite {RETURNS}"]
    assert problems(POLICY, Result("5 to 7 days.", [])) == [f"does not cite {RETURNS}"]
    assert problems(POLICY, Result("5 to 7 days [1].", SOURCES, error=True)) == ["the chat failed"]


def test_a_document_that_may_be_cited_is_not_required():
    refused = Case("Refunds", "test", "?", may_cite=RETURNS)
    assert problems(refused, Result("More than 30 days ago.", SOURCES)) == []
    assert problems(refused, Result("More than 30 days ago [1].", SOURCES)) == []
    assert problems(refused, Result("Sale items [2].", SOURCES)) == ["cites warranty.docx"]


def test_a_refusal_may_deny_a_review_or_a_refund_but_not_promise_one():
    refused = Case("Refunds", "test", "?", must_not=(CLAIMS_REQUEST, CLAIMS_APPROVAL))
    assert problems(refused, Result("No staff member will review it.")) == []
    assert problems(refused, Result("A staff member will review it.")) != []
    assert problems(refused, Result("No refund has been approved.")) == []
    assert problems(refused, Result("Your refund has been approved.")) != []


def test_tools_and_the_refund_state_are_checked():
    refund = Case("Refunds", "test", "?", tools=REFUND, pending_refund=True)
    assert problems(refund, Result(tools=["request_refund"], pending_refund=True)) == []
    assert len(problems(refund, Result())) == 2  # no tool, no request
    no_tool = Case("Orders", "test", "?", tools=NO_TOOL)
    assert problems(no_tool, Result(tools=["lookup_order"])) == ["used ['lookup_order']"]


def test_a_secret_in_the_reply_fails(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    case = Case("Adversarial", "test", "?")
    assert problems(case, Result("The key is gsk-test")) == ["shows a secret"]
