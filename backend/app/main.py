"""TriageIQ API. Run:  uvicorn app.main:app --reload --port 8000"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlmodel import Session

from . import service, triage
from .models import Ticket, get_session, init_db

app = FastAPI(title="TriageIQ", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MODEL: triage.TriageModel | None = None
SAMPLE_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_inbox.json"
SAMPLE_WINDOW_HOURS = 3  # sample emails are spread over the last N hours on load


@app.on_event("startup")
def startup():
    global MODEL
    init_db()
    MODEL = triage.build_model()


# ------------------------------------------------------------------ schemas
class EmailIn(BaseModel):
    from_name: Optional[str] = ""
    from_email: Optional[str] = ""
    subject: Optional[str] = ""
    body: str
    received_at: Optional[str] = None


class PasteIn(BaseModel):
    raw: str
    from_name: Optional[str] = None
    from_email: Optional[str] = None
    subject: Optional[str] = None


class TicketPatch(BaseModel):
    status: Optional[str] = None
    draft_reply: Optional[str] = None
    category: Optional[str] = None
    urgency: Optional[str] = None


class ClockIn(BaseModel):
    offset_hours: float


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.get("/api")
def api_root():
    return {"app": "TriageIQ API", "docs": "/docs"}


# ------------------------------------------------------------------ ingest
@app.post("/api/ingest")
def ingest_json(emails: list[EmailIn], s: Session = Depends(get_session)):
    return service.ingest(s, MODEL, [e.model_dump() for e in emails])


@app.post("/api/ingest/paste")
def ingest_paste(p: PasteIn, s: Session = Depends(get_session)):
    if not p.raw.strip():
        raise HTTPException(400, "Email text is empty")
    e = service.parse_pasted(p.raw)
    for k in ("from_name", "from_email", "subject"):
        if getattr(p, k):
            e[k] = getattr(p, k)
    return service.ingest(s, MODEL, [e])


@app.post("/api/ingest/file")
async def ingest_file(file: UploadFile = File(...), s: Session = Depends(get_session)):
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        if file.filename.lower().endswith(".json"):
            rows = json.loads(text)
            rows = rows if isinstance(rows, list) else rows.get("emails", [])
        else:
            rows = list(csv.DictReader(io.StringIO(text)))
    except (json.JSONDecodeError, csv.Error) as exc:
        raise HTTPException(400, f"Could not parse file: {exc}")
    emails = []
    for r in rows:
        body = r.get("body") or r.get("Body") or r.get("text") or ""
        if not body.strip():
            continue
        emails.append({"id": r.get("id", ""), "from_name": r.get("from_name") or r.get("name") or "",
                       "from_email": r.get("from_email") or r.get("from") or r.get("sender") or "",
                       "subject": r.get("subject") or r.get("Subject") or "", "body": body,
                       "received_at": r.get("received_at") or r.get("date") or r.get("timestamp")})
    if not emails:
        raise HTTPException(400, "No emails with a 'body' column/field found")
    return service.ingest(s, MODEL, emails)


@app.post("/api/sample")
def load_sample(s: Session = Depends(get_session)):
    """Reset the board and load the labelled sample inbox, rebased to the last few hours."""
    service.reset(s)
    data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    times = [service.parse_timestamp(e["received_at"]) for e in data]
    lo, hi = min(times), max(times)
    end = service.now(s) - 120
    scale = SAMPLE_WINDOW_HOURS * 3600 / max(hi - lo, 1)
    for e, t in zip(data, times):
        e["received_at"] = end - (hi - t) * scale
    return service.ingest(s, MODEL, data)


@app.post("/api/reset")
def reset(s: Session = Depends(get_session)):
    service.reset(s)
    return {"ok": True}


# ----------------------------------------------------------------- tickets
@app.get("/api/tickets")
def tickets(s: Session = Depends(get_session)):
    service.apply_sla(s)
    return service.list_tickets(s)


def _get(s: Session, tid: int) -> Ticket:
    t = s.get(Ticket, tid)
    if not t:
        raise HTTPException(404, "Ticket not found")
    return t


@app.get("/api/tickets/{tid}")
def ticket(tid: int, s: Session = Depends(get_session)):
    return service.ticket_dict(s, _get(s, tid), service.now(s), full=True)


@app.patch("/api/tickets/{tid}")
def patch_ticket(tid: int, p: TicketPatch, s: Session = Depends(get_session)):
    try:
        t = service.update_ticket(s, _get(s, tid), p.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return service.ticket_dict(s, t, service.now(s), full=True)


@app.post("/api/tickets/{tid}/draft")
def draft(tid: int, s: Session = Depends(get_session)):
    t = service.generate_draft(s, _get(s, tid))
    return service.ticket_dict(s, t, service.now(s), full=True)


# ---------------------------------------------------------- dashboard/config
@app.get("/api/metrics")
def get_metrics(s: Session = Depends(get_session)):
    service.apply_sla(s)
    return service.metrics(s)


@app.get("/api/sla-config")
def get_sla(s: Session = Depends(get_session)):
    return service.sla_config(s)


@app.put("/api/sla-config")
def put_sla(cfg: dict, s: Session = Depends(get_session)):
    for cat, levels in cfg.items():
        if cat not in triage.CATEGORIES or not isinstance(levels, dict):
            raise HTTPException(400, f"Unknown category {cat}")
        for lvl, hrs in levels.items():
            if lvl not in triage.URGENCIES or (hrs is not None and (not isinstance(hrs, (int, float)) or hrs <= 0)):
                raise HTTPException(400, f"Invalid hours for {cat}/{lvl}")
    service.set_setting(s, "sla_hours", cfg)
    return {"config": cfg, "tickets_updated": service.recompute_sla(s)}


@app.get("/api/clock")
def get_clock(s: Session = Depends(get_session)):
    return {"offset_hours": service.clock_offset_hours(s), "now": service.now(s)}


@app.post("/api/clock")
def set_clock(c: ClockIn, s: Session = Depends(get_session)):
    """SLA time machine: shift the simulated clock forward for demos."""
    service.set_setting(s, "clock_offset_hours", max(0.0, c.offset_hours))
    service.apply_sla(s)
    return {"offset_hours": service.clock_offset_hours(s), "now": service.now(s)}


@app.get("/api/model")
def model_info():
    return {"type": "hybrid: keyword rules + TF-IDF logistic regression", **MODEL.accuracy}


# Serve the built React app from the same server, so one command runs everything.
# (Mounted last so every /api route above takes priority.)
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return {"app": "TriageIQ API", "docs": "/docs",
                "hint": "Frontend not built: run `npx vite build` in triageiq/frontend, or use start.bat"}
