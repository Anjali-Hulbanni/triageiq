import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { CategoryBadge, SentimentDot, SlaPill, STATUSES, UrgencyBadge, CATEGORY_LABEL } from "./ui.jsx";
import IngestPanel from "./IngestPanel.jsx";
import TicketDrawer from "./TicketDrawer.jsx";
import SlaSettings from "./SlaSettings.jsx";

export default function App() {
  const [tickets, setTickets] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [model, setModel] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [showSla, setShowSla] = useState(false);
  const [clock, setClock] = useState(0);
  const [tick, setTick] = useState(0);
  const fetchedAt = useRef(Date.now());
  const [dragId, setDragId] = useState(null);

  const toast = useCallback((msg, kind = "info") => {
    const id = Math.random();
    setToasts((t) => [...t, { id, msg, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [t, m] = await Promise.all([api.tickets(), api.metrics()]);
      fetchedAt.current = Date.now();
      setTickets(t);
      setMetrics(m);
      setClock(m.clock_offset_hours);
    } catch (e) {
      toast(`Backend not reachable: ${e.message}`, "error");
    }
  }, [toast]);

  useEffect(() => {
    refresh();
    api.model().then(setModel).catch(() => {});
    const poll = setInterval(refresh, 5000);
    const sec = setInterval(() => setTick((x) => x + 1), 1000);
    return () => { clearInterval(poll); clearInterval(sec); };
  }, [refresh]);

  // live countdown between polls
  const elapsed = (Date.now() - fetchedAt.current) / 1000;
  const live = (t) => (t.seconds_left == null || t.status === "resolved" ? t.seconds_left : t.seconds_left - elapsed);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return tickets.filter((t) =>
      (filter === "all" || t.category === filter || (filter === "overdue" && t.sla_status === "breached")) &&
      (!q || [t.subject, t.customer_name, t.customer_email, t.order_id, t.summary].join(" ").toLowerCase().includes(q)));
  }, [tickets, filter, query]);

  const reportIngest = (r) => {
    const parts = [];
    if (r.created) parts.push(`${r.created} new ticket${r.created > 1 ? "s" : ""}`);
    if (r.merged) parts.push(`${r.merged} follow-up${r.merged > 1 ? "s" : ""} merged`);
    if (r.duplicate) parts.push(`${r.duplicate} duplicate${r.duplicate > 1 ? "s" : ""} suppressed`);
    toast(`Processed ${r.processed} email${r.processed > 1 ? "s" : ""}: ${parts.join(", ")}`, "ok");
    if (r.processed === 1) {
      const x = r.results[0];
      if (x.action === "merged") {
        const [from, to] = x.urgency.split(" → ");
        const urg = from === to ? `already ${to}` : `urgency ${from} → ${to}`;
        toast(`Merged into #${x.ticket_id} (${x.reason}); ${urg}, SLA tightened`, "warn");
      }
      if (x.action === "duplicate") toast(`Duplicate of #${x.ticket_id} suppressed (${x.reason})`, "warn");
      setOpenId(x.ticket_id);
    }
    refresh();
  };

  const moveTo = async (id, status) => {
    await api.patch(id, { status });
    refresh();
  };

  const changeClock = async (h) => {
    setClock(h);
    await api.setClock(h);
    refresh();
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo">T</span>
          <div>
            <h1>TriageIQ</h1>
            <p>Smart email triage &amp; action board</p>
          </div>
        </div>
        {model && (
          <div className="model" title={`Trained on ${model.train_size} labelled emails; tested on ${model.holdout.n} unseen emails`}>
            Category accuracy <b>{Math.round(model.holdout.category_accuracy * 100)}%</b> · Urgency{" "}
            <b>{Math.round(model.holdout.urgency_exact * 100)}%</b> on {model.holdout.n} unseen emails
          </div>
        )}
        <div className="clock">
          <label>
            SLA time machine <b>{clock > 0 ? `+${clock}h` : "real time"}</b>
            <input type="range" min="0" max="48" step="1" value={clock} onChange={(e) => setClock(+e.target.value)}
              onMouseUp={(e) => changeClock(+e.target.value)} onTouchEnd={(e) => changeClock(+e.target.value)}
              onKeyUp={(e) => changeClock(+e.target.value)} />
          </label>
          {clock > 0 && <button className="ghost" onClick={() => changeClock(0)}>Reset</button>}
          <button className="ghost" onClick={() => setShowSla(true)}>SLA settings</button>
        </div>
      </header>

      <Metrics m={metrics} onFilter={setFilter} />

      {metrics?.outages?.length > 0 && (
        <div className="outage">
          <b>Outage radar:</b>{" "}
          {metrics.outages.map((o) => `${o.customers} customers reported “${o.label}” (tickets ${o.ticket_ids.map((i) => "#" + i).join(", ")})`).join(" · ")}
        </div>
      )}

      <IngestPanel onDone={reportIngest} onError={(m) => toast(m, "error")}
        onReset={async () => { await api.reset(); setOpenId(null); refresh(); toast("Board cleared", "info"); }} />

      <div className="filters">
        {["all", "bug", "refund", "inquiry", "spam", "overdue"].map((f) => (
          <button key={f} className={`chip ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>
            {f === "all" ? "All" : f === "overdue" ? "Overdue" : CATEGORY_LABEL[f]}
          </button>
        ))}
        <input className="search" placeholder="Search customer, order ID, subject…" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>

      <main className="board">
        {STATUSES.map((col) => {
          const items = visible.filter((t) => t.status === col.key);
          return (
            <section key={col.key} className={`column ${dragId ? "droppable" : ""}`}
              onDragOver={(e) => e.preventDefault()}
              onDrop={() => { if (dragId) moveTo(dragId, col.key); setDragId(null); }}>
              <h2>{col.label} <span>{items.length}</span></h2>
              <div className="cards">
                {items.length === 0 && <p className="empty">No tickets</p>}
                {items.map((t) => (
                  <article key={t.id} draggable onDragStart={() => setDragId(t.id)} onDragEnd={() => setDragId(null)}
                    className={`card ${t.sla_status} ${openId === t.id ? "active" : ""}`} onClick={() => setOpenId(t.id)}>
                    <div className="row">
                      <UrgencyBadge level={t.urgency} />
                      <CategoryBadge category={t.category} confidence={t.confidence} />
                      <span className="id">#{t.id}</span>
                    </div>
                    <h3>{t.subject}</h3>
                    <p className="summary">{t.summary}</p>
                    <div className="row meta">
                      <span>{t.customer_name}</span>
                      {t.order_id && <span className="mono">{t.order_id}</span>}
                      {t.email_count > 1 && <span className="thread">{t.email_count} emails</span>}
                      {t.duplicate_count > 0 && <span className="thread">{t.duplicate_count} dup</span>}
                      <SentimentDot sentiment={t.sentiment} />
                    </div>
                    <SlaPill status={t.sla_status} secondsLeft={live(t)} />
                  </article>
                ))}
              </div>
            </section>
          );
        })}
      </main>

      {openId && <TicketDrawer id={openId} onClose={() => setOpenId(null)} onChange={refresh} toast={toast} liveTick={tick} />}
      {showSla && <SlaSettings onClose={() => { setShowSla(false); refresh(); }} toast={toast} />}

      <div className="toasts">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>)}
      </div>
    </div>
  );
}

function Metrics({ m, onFilter }) {
  if (!m) return <div className="metrics" />;
  const items = [
    ["Open tickets", m.open, null],
    ["Critical", m.critical_open, null],
    ["At risk", m.at_risk, null],
    ["Overdue", m.breached, "overdue"],
    ["Follow-ups merged", m.follow_ups_merged, null],
    ["Duplicates suppressed", m.duplicates_suppressed, null],
    ["Avg time left", m.avg_hours_left != null ? `${m.avg_hours_left}h` : "–", null],
    ["Resolved", m.resolved, null],
  ];
  return (
    <div className="metrics">
      {items.map(([label, val, f]) => (
        <button key={label} className={`metric ${label === "Overdue" && m.breached ? "alarm" : ""}`} onClick={() => f && onFilter(f)}>
          <span className="val">{val}</span>
          <span className="lbl">{label}</span>
        </button>
      ))}
    </div>
  );
}
