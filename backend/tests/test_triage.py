from app.triage import (
    bump, check_guardrails, clean_body, draft_reply, extract, normalize_subject, score_urgency, sla_status,
    thread_score, THREAD_THRESHOLD, TriageModel,
)


def ticket(**kw):
    base = {"sender_emails": ["priya.sharma@gmail.com"], "subjects": ["Charged twice for ORD-45821"],
            "bodies": ["I was charged twice for ORD-45821. Please refund the duplicate payment."],
            "order_id": "ORD-45821", "category": "refund"}
    base.update(kw)
    return base


def new(**kw):
    base = {"from_email": "priya.sharma@gmail.com", "subject": "Still no refund",
            "body": "No response about my double charge on order 45821.", "order_id": "ORD-45821", "category": "refund"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- extraction
def test_order_id_formats():
    for text in ["ORD-45821", "#45821", "order no. 45821", "Order ID 45821", "ORD45821", "order number: 45821"]:
        assert extract("x", f"Problem with {text} please help", "refund").order_id == "ORD-45821", text


def test_account_id_and_action():
    x = extract("Dashboard", "Dashboard not loading for ACC-7781", "bug")
    assert x.account_id == "ACC-7781"
    assert x.requested_action == "Fix bug"


def test_clean_body_strips_quotes():
    body = "Still waiting!\n\nOn Mon, Priya wrote:\n> old text"
    assert clean_body(body) == "Still waiting!"


def test_normalize_subject():
    assert normalize_subject("Re: Fwd: RE: Dashboard not loading!") == "dashboard not loading"


# ------------------------------------------------------------------ threading
def test_follow_up_with_new_subject_merges():
    s, _, reasons = thread_score(new(), ticket())
    assert s >= THREAD_THRESHOLD, reasons


def test_different_address_same_order_merges():
    s, _, reasons = thread_score(new(from_email="priya.sharma.work@gmail.com"), ticket())
    assert s >= THREAD_THRESHOLD, reasons


def test_different_customers_similar_text_do_not_merge():
    s, _, _ = thread_score(
        new(from_email="rahul@gmail.com", order_id="ORD-99999",
            body="I was charged twice for ORD-99999. Please refund the duplicate payment."),
        ticket())
    assert s < THREAD_THRESHOLD


def test_same_sender_unrelated_issue_does_not_merge():
    s, _, _ = thread_score(
        new(subject="Do you ship to Goa?", body="What are the shipping charges to Goa?", order_id=None, category="inquiry"),
        ticket())
    assert s < THREAD_THRESHOLD


# -------------------------------------------------------------------- urgency
def test_urgency_levels():
    assert score_urgency("Site DOWN", "Checkout broken for all users", "bug").level == "critical"
    assert score_urgency("Legal", "I will file in consumer court", "refund").level == "critical"
    assert score_urgency("Typo", "Small thing, a typo on the page", "bug").level == "low"
    assert score_urgency("Shipping", "How long does delivery take?", "inquiry").level == "low"
    assert score_urgency("Win", "You won!!! claim now", "spam").level == "low"


def test_bump_caps_at_critical():
    assert bump("high") == "critical"
    assert bump("critical") == "critical"


# ------------------------------------------------------------------- classify
def test_rules_only_classifier():
    m = TriageModel()  # untrained: rules only, works offline
    assert m.classify("Refund", "Please refund my money", "a@b.com").category == "refund"
    assert m.classify("Prize", "You are the winner, claim your prize", "x@win.xyz").category == "spam"
    assert m.classify("App", "The app crashes with an error", "a@b.com").category == "bug"


# ------------------------------------------------------------------------ SLA
def test_sla_status():
    assert sla_status(0, 100, 50) == ("on_track", 0.5)
    assert sla_status(0, 100, 80)[0] == "at_risk"
    assert sla_status(0, 100, 120)[0] == "breached"
    assert sla_status(0, None, 999)[0] == "none"


# -------------------------------------------------------------------- drafts
def test_draft_has_no_forbidden_promises():
    t = {"customer_name": "Priya Sharma", "order_id": "ORD-1", "category": "refund", "summary": "charged twice", "email_count": 2}
    draft, flags = draft_reply(t, 24)
    assert flags == [] and "ORD-1" in draft and "follow up" in draft


def test_guardrail_flags_promises():
    assert check_guardrails("Your refund has been processed and will be delivered by Monday")
