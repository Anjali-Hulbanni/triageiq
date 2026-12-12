"""End-to-end tests through the HTTP API, including the three demo moments."""
import json
import os
import tempfile
from collections import defaultdict

os.environ["TRIAGEIQ_DB"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db").replace("\\", "/")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import SAMPLE_PATH, app  # noqa: E402

client = TestClient(app)
client.__enter__()  # run startup (init db + train model)


def paste(raw):
    r = client.post("/api/ingest/paste", json={"raw": raw})
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


def test_sample_inbox_threading_matches_labels():
    r = client.post("/api/sample").json()
    assert r["processed"] == 99
    data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    # map each email (by ext id) to the ticket it landed in
    by_ticket = defaultdict(set)
    for t in client.get("/api/tickets").json():
        for e in client.get(f"/api/tickets/{t['id']}").json()["emails"]:
            by_ticket[t["id"]].add(e["ext_id"])
    truth = {e["id"]: e["thread_group"] for e in data}
    # pairwise precision/recall of "same ticket" decisions
    pred_pairs = {tuple(sorted((a, b))) for ids in by_ticket.values() for a in ids for b in ids if a < b}
    groups = defaultdict(set)
    for eid, g in truth.items():
        groups[g].add(eid)
    true_pairs = {tuple(sorted((a, b))) for ids in groups.values() for a in ids for b in ids if a < b}
    precision = len(pred_pairs & true_pairs) / max(len(pred_pairs), 1)
    recall = len(pred_pairs & true_pairs) / max(len(true_pairs), 1)
    print(f"threading precision={precision:.2f} recall={recall:.2f} tickets={len(by_ticket)} expected={len(groups)}")
    assert precision >= 0.9 and recall >= 0.8


def test_demo_moments_merge_duplicate_breach():
    client.post("/api/reset")
    first = paste("From: Priya Sharma <priya.sharma@gmail.com>\nSubject: Charged twice for ORD-45821\n\n"
                  "I was charged twice for ORD-45821, Rs 2,499 two times. Please refund the duplicate payment.")
    assert first["action"] == "created"
    tid = first["ticket_id"]
    t0 = client.get(f"/api/tickets/{tid}").json()

    # 1. follow-up with a NEW subject merges and escalates
    follow = paste("From: Priya Sharma <priya.sharma@gmail.com>\nSubject: Still waiting!!\n\n"
                   "Still no refund for order 45821?? This is unacceptable.")
    assert follow["action"] == "merged" and follow["ticket_id"] == tid
    t1 = client.get(f"/api/tickets/{tid}").json()
    assert t1["email_count"] == 2
    assert ["low", "medium", "high", "critical"].index(t1["urgency"]) > ["low", "medium", "high", "critical"].index(t0["urgency"])
    assert t1["sla_due"] <= t0["sla_due"]

    # 2. exact resend from a second address is suppressed as duplicate
    dup = paste("From: Priya Sharma <priya.sharma.work@gmail.com>\nSubject: Fwd: Charged twice for ORD-45821\n\n"
                "I was charged twice for ORD-45821, Rs 2,499 two times. Please refund the duplicate payment.")
    assert dup["action"] == "duplicate" and dup["ticket_id"] == tid

    # a different customer with similar text gets their OWN ticket
    other = paste("From: Rahul <rahul.verma@yahoo.in>\nSubject: Charged twice\n\n"
                  "I was charged twice for ORD-99812. Please refund the duplicate payment.")
    assert other["action"] == "created" and other["ticket_id"] != tid

    # 3. time machine -> SLA breach -> auto-escalation
    client.post("/api/clock", json={"offset_hours": 30})
    t3 = next(t for t in client.get("/api/tickets").json() if t["id"] == other["ticket_id"])
    assert t3["sla_status"] == "breached" and t3["urgency"] == "critical" and t3["escalation_level"] == 2
    m = client.get("/api/metrics").json()
    assert m["breached"] >= 1 and m["duplicates_suppressed"] == 1 and m["follow_ups_merged"] == 1
    client.post("/api/clock", json={"offset_hours": 0})


def test_workflow_states_and_draft():
    client.post("/api/reset")
    tid = paste("From: a@b.com\nSubject: App crash\n\nThe app crashes when I open my orders page.")["ticket_id"]
    t = client.post(f"/api/tickets/{tid}/draft").json()
    assert t["status"] == "draft_ready" and t["draft_reply"] and t["guardrail_flags"] == []
    t = client.patch(f"/api/tickets/{tid}", json={"draft_reply": "We will refund you today."}).json()
    assert t["guardrail_flags"]  # unsafe promise flagged
    for st in ("ticket_created", "resolved"):
        t = client.patch(f"/api/tickets/{tid}", json={"status": st}).json()
        assert t["status"] == st
    assert client.patch(f"/api/tickets/{tid}", json={"status": "bogus"}).status_code == 400


def test_csv_upload():
    client.post("/api/reset")
    csv_text = "from_name,from_email,subject,body\nAsha,asha@x.com,Refund,Please refund order ORD-12345\n"
    r = client.post("/api/ingest/file", files={"file": ("e.csv", csv_text, "text/csv")})
    assert r.status_code == 200 and r.json()["created"] == 1


def test_sla_config_change_updates_open_tickets():
    client.post("/api/reset")
    tid = paste("From: a@b.com\nSubject: Site down\n\nThe website is down for all users!")["ticket_id"]
    before = client.get(f"/api/tickets/{tid}").json()["sla_due"]
    cfg = client.get("/api/sla-config").json()
    cfg["bug"]["critical"] = 1
    r = client.put("/api/sla-config", json=cfg).json()
    assert r["tickets_updated"] >= 1
    after = client.get(f"/api/tickets/{tid}").json()["sla_due"]
    assert round(before - after) == 3 * 3600  # 4h -> 1h
    cfg["bug"]["critical"] = 4
    client.put("/api/sla-config", json=cfg)


def test_frontend_or_api_root_served():
    assert client.get("/api").json()["app"] == "TriageIQ API"
    r = client.get("/")
    assert r.status_code == 200
