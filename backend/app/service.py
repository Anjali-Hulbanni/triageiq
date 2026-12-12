"""Business logic: ingest -> triage -> thread/dedupe -> SLA -> board."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from sqlmodel import Session, delete, select

from . import triage
from .models import Email, Event, Setting, Ticket

STATUSES = ["new", "draft_ready", "ticket_created", "resolved"]


# ------------------------------------------------------------------ settings
def get_setting(s: Session, key: str, default):
    row = s.get(Setting, key)
    return json.loads(row.value) if row else default


def set_setting(s: Session, key: str, value):
    row = s.get(Setting, key) or Setting(key=key, value="")
    row.value = json.dumps(value)
    s.add(row)
    s.commit()


def sla_config(s: Session) -> dict:
    return get_setting(s, "sla_hours", triage.DEFAULT_SLA_HOURS)


def clock_offset_hours(s: Session) -> float:
    return float(get_setting(s, "clock_offset_hours", 0))


def now(s: Session) -> float:
    """Simulated clock: real time + demo offset (the SLA 'time machine')."""
    return time.time() + clock_offset_hours(s) * 3600


def sla_hours_for(s: Session, category: str, urgency: str):
    return sla_config(s).get(category, {}).get(urgency)


def log(s: Session, ticket_id: int, kind: str, msg: str, ts: float | None = None):
    s.add(Event(ticket_id=ticket_id, ts=ts or now(s), kind=kind, message=msg))


# ---------------------------------------------------------------- parsing
def parse_timestamp(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def parse_pasted(raw: str) -> dict:
    """Accept a pasted email, optionally with From:/Subject:/Date: header lines."""
    headers, body_lines, in_headers = {}, [], True
    for line in raw.strip().splitlines():
        low = line.lower()
        if in_headers and any(low.startswith(h) for h in ("from:", "subject:", "date:", "to:")):
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
            continue
        in_headers = False if line.strip() else in_headers
        body_lines.append(line)
    sender = headers.get("from", "")
    name, email = sender, sender
    if "<" in sender and ">" in sender:
        name = sender.split("<")[0].strip().strip('"')
        email = sender.split("<")[1].split(">")[0].strip()
    elif "@" in sender:
        name = sender.split("@")[0].replace(".", " ").title()
    return {"from_name": name or "Unknown sender", "from_email": email or "unknown@pasted.local",
            "subject": headers.get("subject", ""), "body": "\n".join(body_lines).strip(),
            "received_at": headers.get("date")}


# ------------------------------------------------------------- core logic
def _ticket_context(t: Ticket, emails: list[Email]) -> dict:
    return {"sender_emails": list({e.from_email for e in emails}), "subjects": [e.subject for e in emails],
            "bodies": [e.body for e in emails], "order_id": t.order_id, "category": t.category,
            "open": t.status != "resolved", "action": t.requested_action, "last_ts": max((e.received_at for e in emails), default=t.created_at)}


def process_email(s: Session, model: triage.TriageModel, raw: dict) -> dict:
    """Triage one email. Returns what happened: created | merged | duplicate."""
    subject, body = raw.get("subject") or "", raw.get("body") or ""
    sender = (raw.get("from_email") or "unknown@pasted.local").strip()
    ts = parse_timestamp(raw.get("received_at")) or now(s)

    c = model.classify(subject, body, sender)
    u = triage.score_urgency(subject, body, c.category)
    x = triage.extract(subject, body, c.category)

    # ---- context-aware threading: compare against every existing ticket
    new = {"from_email": sender, "subject": subject, "body": body, "order_id": x.order_id, "category": c.category, "ts": ts,
           "action": x.requested_action}
    best, best_score, best_sim, best_reasons = None, 0.0, 0.0, []
    emails_by_ticket: dict[int, list[Email]] = {}
    for e in s.exec(select(Email)).all():  # one query, not one per ticket
        emails_by_ticket.setdefault(e.ticket_id, []).append(e)
    for t in s.exec(select(Ticket)).all():
        if (t.category == "spam") != (c.category == "spam"):
            continue  # spam never merges with real issues
        score, sim, reasons = triage.thread_score(new, _ticket_context(t, emails_by_ticket.get(t.id, [])))
        if score > best_score:
            best, best_score, best_sim, best_reasons = t, score, sim, reasons

    email = Email(ext_id=str(raw.get("id", "")), from_name=raw.get("from_name") or "", from_email=sender,
                  subject=subject, body=body, received_at=ts, predicted_category=c.category,
                  predicted_urgency=u.level, order_id=x.order_id)

    if best and best_score >= triage.THREAD_THRESHOLD:
        t = best
        email.ticket_id = t.id
        why = ", ".join(best_reasons)
        if best_sim >= triage.DUPLICATE_SIMILARITY:
            email.kind, email.merge_reason = "duplicate", f"Duplicate suppressed ({why})"
            t.duplicate_count += 1
            log(s, t.id, "duplicate", f"Duplicate email suppressed: {why}", ts)
            result = {"action": "duplicate", "ticket_id": t.id, "reason": why}
        else:
            email.kind, email.merge_reason = "follow_up", f"Merged as follow-up ({why})"
            old = t.urgency
            t.urgency = triage.bump(max(t.urgency, u.level, key=triage.URGENCIES.index))
            t.email_count += 1
            t.urgency_reasons = json.dumps(json.loads(t.urgency_reasons) + [f"follow-up #{t.email_count - 1} received"])
            if u.sentiment_score < t.sentiment_score:
                t.sentiment, t.sentiment_score = u.sentiment, u.sentiment_score
            if not t.order_id and x.order_id:
                t.order_id = x.order_id
            hours = sla_hours_for(s, t.category, t.urgency)
            if hours is not None:
                tighter = t.sla_start + hours * 3600
                t.sla_due = min(t.sla_due, tighter) if t.sla_due else tighter
            if t.status == "resolved":
                t.status, t.resolved_at = "new", None
                log(s, t.id, "status", "Re-opened by customer follow-up", ts)
            log(s, t.id, "merged", f"Follow-up merged ({why}); urgency {old} → {t.urgency}", ts)
            result = {"action": "merged", "ticket_id": t.id, "reason": why, "urgency": f"{old} → {t.urgency}"}
        t.updated_at = ts
        s.add(t)
        s.add(email)
        s.flush()
        return result

    hours = sla_hours_for(s, c.category, u.level)
    t = Ticket(category=c.category, confidence=c.confidence, reasons=json.dumps(c.reasons), urgency=u.level,
               urgency_reasons=json.dumps(u.reasons), sentiment=u.sentiment, sentiment_score=u.sentiment_score,
               customer_name=raw.get("from_name") or sender.split("@")[0], customer_email=sender,
               order_id=x.order_id, account_id=x.account_id, subject=subject or "(no subject)", summary=x.summary,
               requested_action=x.requested_action, sla_start=ts,
               sla_due=ts + hours * 3600 if hours is not None else None, created_at=ts, updated_at=ts)
    s.add(t)
    s.flush()
    s.refresh(t)
    email.ticket_id = t.id
    s.add(email)
    log(s, t.id, "created", f"Ticket created: {c.category} ({round(c.confidence * 100)}%), urgency {u.level}", ts)
    s.flush()
    return {"action": "created", "ticket_id": t.id, "category": c.category, "urgency": u.level}


def ingest(s: Session, model, emails: list[dict]) -> dict:
    emails = sorted(emails, key=lambda e: parse_timestamp(e.get("received_at")) or now(s))
    results = [process_email(s, model, e) for e in emails]
    s.commit()  # one transaction per ingest batch
    apply_sla(s)
    summary = {k: sum(r["action"] == k for r in results) for k in ("created", "merged", "duplicate")}
    return {"processed": len(results), **summary, "results": results}


# --------------------------------------------------------------------- SLA
def apply_sla(s: Session):
    """Auto-escalate tickets approaching or past their deadline (idempotent)."""
    t_now = now(s)
    changed = False
    for t in s.exec(select(Ticket).where(Ticket.status != "resolved")).all():
        status, used = triage.sla_status(t.sla_start, t.sla_due, t_now)
        if status == "breached" and t.escalation_level < 2:
            old = t.urgency
            t.urgency, t.escalation_level = "critical", 2
            log(s, t.id, "breached", f"SLA breached — escalated {old} → critical and flagged overdue", t_now)
            changed = True
        elif status == "at_risk" and t.escalation_level < 1:
            old = t.urgency
            t.urgency, t.escalation_level = triage.bump(t.urgency), 1
            log(s, t.id, "escalated", f"{round(used * 100)}% of SLA used — auto-escalated {old} → {t.urgency}", t_now)
            changed = True
        if changed:
            s.add(t)
    if changed:
        s.commit()


# ------------------------------------------------------------ serializing
def ticket_dict(s: Session, t: Ticket, t_now: float, full: bool = False) -> dict:
    status, used = triage.sla_status(t.sla_start, t.sla_due, t_now if t.status != "resolved" else (t.resolved_at or t_now))
    d = {
        "id": t.id, "category": t.category, "confidence": t.confidence, "reasons": json.loads(t.reasons),
        "urgency": t.urgency, "urgency_reasons": json.loads(t.urgency_reasons), "sentiment": t.sentiment,
        "sentiment_score": t.sentiment_score, "customer_name": t.customer_name, "customer_email": t.customer_email,
        "order_id": t.order_id, "account_id": t.account_id, "subject": t.subject, "summary": t.summary,
        "requested_action": t.requested_action, "status": t.status, "sla_start": t.sla_start, "sla_due": t.sla_due,
        "sla_status": status if t.status != "resolved" else ("met" if status != "breached" else "missed"),
        "sla_used": round(used, 3), "seconds_left": (t.sla_due - t_now) if t.sla_due else None,
        "escalation_level": t.escalation_level, "email_count": t.email_count, "duplicate_count": t.duplicate_count,
        "draft_reply": t.draft_reply, "guardrail_flags": json.loads(t.guardrail_flags), "created_at": t.created_at,
    }
    if full:
        d["emails"] = [e.model_dump() for e in s.exec(select(Email).where(Email.ticket_id == t.id).order_by(Email.received_at)).all()]
        d["events"] = [e.model_dump() for e in s.exec(select(Event).where(Event.ticket_id == t.id).order_by(Event.ts)).all()]
    return d


def priority_key(d: dict):
    spam = d["category"] == "spam"
    left = d["seconds_left"] if d["seconds_left"] is not None else 1e12
    return (spam, -triage.URGENCIES.index(d["urgency"]), left)


def list_tickets(s: Session) -> list[dict]:
    t_now = now(s)
    items = [ticket_dict(s, t, t_now) for t in s.exec(select(Ticket)).all()]
    return sorted(items, key=priority_key)


def metrics(s: Session) -> dict:
    t_now = now(s)
    items = [ticket_dict(s, t, t_now) for t in s.exec(select(Ticket)).all()]
    open_items = [d for d in items if d["status"] != "resolved"]
    resolved = [d for d in items if d["status"] == "resolved"]
    lefts = [d["seconds_left"] for d in open_items if d["seconds_left"] is not None and d["seconds_left"] > 0]
    emails = s.exec(select(Email)).all()
    return {
        "server_now": t_now, "clock_offset_hours": clock_offset_hours(s),
        "total_tickets": len(items), "open": len(open_items), "resolved": len(resolved),
        "breached": sum(d["sla_status"] == "breached" for d in open_items),
        "at_risk": sum(d["sla_status"] == "at_risk" for d in open_items),
        "critical_open": sum(d["urgency"] == "critical" for d in open_items),
        "emails_ingested": len(emails),
        "follow_ups_merged": sum(e.kind == "follow_up" for e in emails),
        "duplicates_suppressed": sum(e.kind == "duplicate" for e in emails),
        "avg_hours_left": round(sum(lefts) / len(lefts) / 3600, 1) if lefts else None,
        "sla_met_rate": round(sum(d["sla_status"] == "met" for d in resolved) / len(resolved), 2) if resolved else None,
        "by_status": {k: sum(d["status"] == k for d in items) for k in STATUSES},
        "by_category": {k: sum(d["category"] == k for d in open_items) for k in triage.CATEGORIES},
        "by_urgency": {k: sum(d["urgency"] == k for d in open_items) for k in triage.URGENCIES},
        "outages": outage_radar(s, t_now),
    }


def outage_radar(s: Session, t_now: float, window_h: float = 6, min_size: int = 3) -> list[dict]:
    """Bonus: cluster similar bug reports from different customers in a recent window."""
    bugs = [t for t in s.exec(select(Ticket).where(Ticket.category == "bug")).all()
            if t.status != "resolved" and t_now - t.created_at <= window_h * 3600]
    clusters, used = [], set()
    for a in bugs:
        if a.id in used:
            continue
        group = [a] + [b for b in bugs if b.id != a.id and b.id not in used
                       and triage.text_similarity(a.summary + " " + a.subject, b.summary + " " + b.subject) >= 0.25]
        customers = {g.customer_email for g in group}
        if len(customers) >= min_size:
            used |= {g.id for g in group}
            clusters.append({"label": a.subject, "ticket_ids": [g.id for g in group], "customers": len(customers)})
    return clusters


# ---------------------------------------------------------------- workflow
def update_ticket(s: Session, t: Ticket, changes: dict) -> Ticket:
    t_now = now(s)
    if "draft_reply" in changes and changes["draft_reply"] is not None:
        t.draft_reply = changes["draft_reply"]
        t.guardrail_flags = json.dumps(triage.check_guardrails(t.draft_reply))
        if t.status == "new" and t.draft_reply.strip():
            t.status = "draft_ready"
    for field in ("category", "urgency"):
        if changes.get(field) and changes[field] != getattr(t, field):
            log(s, t.id, "status", f"Agent changed {field}: {getattr(t, field)} → {changes[field]}", t_now)
            setattr(t, field, changes[field])
            if field == "category" or field == "urgency":
                hours = sla_hours_for(s, t.category, t.urgency)
                t.sla_due = t.sla_start + hours * 3600 if hours is not None else None
    if changes.get("status") and changes["status"] != t.status:
        if changes["status"] not in STATUSES:
            raise ValueError("invalid status")
        log(s, t.id, "status", f"Status {t.status} → {changes['status']}", t_now)
        t.status = changes["status"]
        t.resolved_at = t_now if t.status == "resolved" else None
    t.updated_at = t_now
    s.add(t)
    s.commit()
    s.refresh(t)
    return t


def generate_draft(s: Session, t: Ticket) -> Ticket:
    d = ticket_dict(s, t, now(s))
    hours = sla_hours_for(s, t.category, t.urgency)
    draft, flags = triage.draft_reply(d, hours)
    t.draft_reply, t.guardrail_flags = draft, json.dumps(flags)
    if t.status == "new":
        t.status = "draft_ready"
    log(s, t.id, "draft", "Reply draft generated (grounded in thread; no refund/status promises)")
    s.add(t)
    s.commit()
    s.refresh(t)
    return t


def recompute_sla(s: Session) -> int:
    """After SLA targets change, re-derive every open ticket's deadline from the new hours."""
    count = 0
    for t in s.exec(select(Ticket).where(Ticket.status != "resolved")).all():
        hours = sla_hours_for(s, t.category, t.urgency)
        new_due = t.sla_start + hours * 3600 if hours is not None else None
        if new_due != t.sla_due:
            t.sla_due = new_due
            log(s, t.id, "status", f"SLA target changed: deadline now {hours}h from first email" if hours else "SLA removed")
            s.add(t)
            count += 1
    s.commit()
    apply_sla(s)
    return count


def reset(s: Session):
    for model in (Event, Email, Ticket):
        s.exec(delete(model))
    s.commit()
    set_setting(s, "clock_offset_hours", 0)
