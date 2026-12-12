# TriageIQ – Smart Email Triage & Action Board

HackIgnite 1.0 · PS01. TriageIQ turns a messy support inbox into a prioritised, SLA-tracked action board. It classifies each email, scores urgency and sentiment, extracts details, merges follow-ups, suppresses duplicates, and auto-escalates tickets as their SLA runs out. Every decision shows **why** it was made.

## Run it (Windows) — easiest

Double-click **`start.bat`** in the `triageiq` folder. It sets up anything missing, builds the frontend and serves the whole app (page + API) at **http://localhost:8000**, then opens your browser. Keep the window open; press Ctrl+C to stop.

- Another port: run `start.bat 8001` from a terminal and open http://localhost:8001.
- "Port already in use": an older TriageIQ server is still running; close its window first.
- Only one server is needed. Don't also run the separate backend/frontend commands below.

## Run it — developer mode (live reload)

Backend (FastAPI + SQLite), from `triageiq/backend`:

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Frontend (React + Vite), from `triageiq/frontend`:

```powershell
npx vite --port 5173
```

Open http://localhost:5173. The API docs are at http://localhost:8000/docs.
The dev server forwards `/api` to port 8000. If your backend uses another port, start Vite with `$env:BACKEND_PORT=8001; npx vite --port 5173`.

First-time setup on a new machine:

```powershell
cd backend; python -m venv .venv; .venv\Scripts\python -m pip install fastapi "uvicorn[standard]" sqlmodel scikit-learn vaderSentiment python-multipart pytest httpx
cd ..\frontend; npm install
```

Run the tests: `cd backend; .venv\Scripts\python -m pytest -q` (18 tests: engine unit tests plus end-to-end API tests).

## How it works

| Step | Code | Technique |
| --- | --- | --- |
| Ingest | `main.py` `/api/ingest/*`, `/api/sample` | Paste (with optional From/Subject headers), CSV/JSON upload, one-click sample inbox |
| Classify | `triage.py` `TriageModel.classify` | Keyword rules + TF-IDF logistic regression, blended 50/50; confidence + reason tags. Works rules-only if the model isn't trained |
| Urgency & sentiment | `score_urgency` | VADER sentiment + critical/high/low signal patterns. Only critical signals (outage, legal, data loss, security), follow-ups or SLA escalation make a ticket critical |
| Extraction | `extract` | Regex for order IDs (ORD-123, #12345, "order no. 12345"…) and ACC- accounts; first meaningful sentence as summary; requested-action patterns |
| Threading & dedupe | `thread_score` | Score vs every ticket: same sender +0.4, same person/other address +0.3, same order +0.4 (different orders −0.6), same subject +0.2, text similarity up to +0.3, follow-up wording on a recent open issue +0.2. Score ≥ 0.6 merges; similarity ≥ 0.9 means a duplicate (suppressed, logged) |
| SLA | `service.apply_sla` | Deadline = first email + hours[category][urgency] (configurable). 75% used → at risk, auto-escalate one level. 100% → breached, escalate to critical. Follow-ups tighten the deadline, never loosen it |
| Drafts | `draft_reply`, `check_guardrails` | Template replies grounded in extracted facts. A guardrail flags promises of refunds or delivery dates |
| Outage radar (bonus) | `service.outage_radar` | 3+ customers reporting similar bugs in 6h shows a banner |

## Measured results

- Sample inbox (99 emails, 82 true issues): threading precision 1.00, recall 1.00; category accuracy 94.9%; urgency 86.9% exact, 97% within one level.
- Hand-written set (20 emails, not used for training): 100% category and urgency. Caveat: the rules were tuned after looking at these, so write a fresh unseen set before you quote this number.

## 3-minute demo

1. **Load Sample Inbox.** 99 emails become 82 tickets, with 11 follow-ups merged and 6 duplicates suppressed.
2. Open a card and show "Why TriageIQ decided this", the extracted details and the thread.
3. **Fill example follow-up → Triage email.** It merges into Priya's ticket #2 with a reason, and the SLA tightens.
4. **Fill example duplicate → Triage email.** The duplicate is suppressed (same person, different address, same order).
5. Drag the **SLA time machine** to +8h. Tickets go overdue, auto-escalate to critical and jump to the top.
6. **Generate draft**, edit it, then move the ticket New → Draft Ready → Ticket Created → Resolved.
7. Click **Reset** on the time machine before handing over to the judges.

## Project layout

```
backend/
  app/triage.py    pure NLP + rules engine (no web code)
  app/service.py   ingest, threading, SLA, metrics, workflow
  app/main.py      FastAPI routes
  app/models.py    SQLite tables
  data/            generate_dataset.py, sample_inbox.json/.csv, holdout_judge.json
  tests/           test_triage.py, test_api.py
frontend/src/      App.jsx (board + metrics), TicketDrawer.jsx, IngestPanel.jsx, SlaSettings.jsx
```
