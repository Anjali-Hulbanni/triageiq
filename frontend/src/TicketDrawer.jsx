import { useEffect, useState } from "react";
import { api } from "./api.js";
import { CategoryBadge, fmtTime, SentimentDot, SlaPill, STATUSES, URGENCIES, UrgencyBadge } from "./ui.jsx";

export default function TicketDrawer({ id, onClose, onChange, toast }) {
  const [t, setT] = useState(null);
  const [draft, setDraft] = useState("");
  const [loadedAt, setLoadedAt] = useState(Date.now());

  const load = async () => {
    const d = await api.ticket(id);
    setT(d);
    setDraft(d.draft_reply || "");
    setLoadedAt(Date.now());
  };

  useEffect(() => { load().catch((e) => toast(e.message, "error")); }, [id]); // eslint-disable-line

  if (!t) return <aside className="drawer"><p>Loading…</p></aside>;

  const update = async (fn, msg) => {
    try {
      const d = await fn();
      setT(d);
      setDraft(d.draft_reply || "");
      setLoadedAt(Date.now());
      if (msg) toast(msg, "ok");
      onChange();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const left = t.seconds_left == null || t.status === "resolved" ? t.seconds_left : t.seconds_left - (Date.now() - loadedAt) / 1000;
  const idx = STATUSES.findIndex((s) => s.key === t.status);
  const next = STATUSES[idx + 1];

  return (
    <aside className="drawer">
      <div className="drawer-head">
        <span className="id">Ticket #{t.id}</span>
        <button className="ghost" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <h2>{t.subject}</h2>
      <div className="row">
        <UrgencyBadge level={t.urgency} />
        <CategoryBadge category={t.category} confidence={t.confidence} />
        <SentimentDot sentiment={t.sentiment} />
      </div>
      <SlaPill status={t.sla_status} secondsLeft={left} />

      <section className="why">
        <h4>Why TriageIQ decided this</h4>
        <ul>
          {t.reasons.map((r, i) => <li key={"c" + i}><b>Category:</b> {r}</li>)}
          {t.urgency_reasons.map((r, i) => <li key={"u" + i}><b>Urgency:</b> {r}</li>)}
          {t.escalation_level > 0 && <li><b>SLA:</b> auto-escalated (level {t.escalation_level})</li>}
        </ul>
      </section>

      <section className="facts">
        <h4>Extracted details</h4>
        <dl>
          <dt>Customer</dt><dd>{t.customer_name} &lt;{t.customer_email}&gt;</dd>
          <dt>Order / account</dt><dd className="mono">{t.order_id || t.account_id || "—"}</dd>
          <dt>Summary</dt><dd>{t.summary}</dd>
          <dt>Requested action</dt><dd>{t.requested_action}</dd>
          <dt>SLA deadline</dt><dd>{t.sla_due ? fmtTime(t.sla_due) : "None (spam)"}</dd>
        </dl>
        <div className="row">
          <label>Category
            <select value={t.category} onChange={(e) => update(() => api.patch(t.id, { category: e.target.value }), "Category updated")}>
              {["bug", "refund", "inquiry", "spam"].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
          <label>Urgency
            <select value={t.urgency} onChange={(e) => update(() => api.patch(t.id, { urgency: e.target.value }), "Urgency updated")}>
              {URGENCIES.map((u) => <option key={u} value={u}>{u}</option>)}
            </select>
          </label>
          <label>Status
            <select value={t.status} onChange={(e) => update(() => api.patch(t.id, { status: e.target.value }),
              `Moved to ${STATUSES.find((s) => s.key === e.target.value).label}`)}>
              {STATUSES.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </select>
          </label>
        </div>
      </section>

      <section className="reply">
        <h4>Reply draft</h4>
        <textarea rows={7} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Generate a draft or write a reply…" />
        {t.guardrail_flags.length > 0 && (
          <p className="guard">Needs review: the reply may promise something unverified ({t.guardrail_flags.join(", ")}).</p>
        )}
        <div className="row">
          <button className="ghost" onClick={() => update(() => api.draft(t.id), "Draft generated")}>Generate draft</button>
          <button className="ghost" disabled={draft === (t.draft_reply || "")} onClick={() => update(() => api.patch(t.id, { draft_reply: draft }), "Draft saved")}>Save draft</button>
          {next && <button className="primary" onClick={() => update(() => api.patch(t.id, { status: next.key }), `Moved to ${next.label}`)}>Move to {next.label} →</button>}
        </div>
      </section>

      <section className="thread">
        <h4>Email thread ({t.emails.length})</h4>
        {t.emails.map((e) => (
          <div key={e.id} className={`mail ${e.kind}`}>
            <div className="mail-head">
              <b>{e.from_name || e.from_email}</b> <span>{e.from_email}</span> <span>{fmtTime(e.received_at)}</span>
            </div>
            {e.kind !== "original" && <div className={`merge ${e.kind}`}>{e.merge_reason}</div>}
            <div className="mail-subj">{e.subject}</div>
            <p>{e.body}</p>
          </div>
        ))}
      </section>

      <section className="events">
        <h4>Activity</h4>
        <ul>
          {t.events.map((ev) => <li key={ev.id} className={ev.kind}><span>{fmtTime(ev.ts)}</span> {ev.message}</li>)}
        </ul>
      </section>
    </aside>
  );
}
