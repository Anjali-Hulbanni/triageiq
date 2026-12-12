import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { CategoryBadge, SentimentDot, SlaPill, STATUSES, UrgencyBadge, CATEGORY_LABEL } from "./ui.jsx";
import IngestPanel from "./IngestPanel.jsx";
import TicketDrawer from "./TicketDrawer.jsx";
import SlaSettings from "./SlaSettings.jsx";

// Every filter (chip or stat tile) is a predicate over a ticket.
const FILTERS = {
  all: { label: "All tickets", test: () => true },
  open: { label: "Open tickets", test: (t) => t.status !== "resolved" },
  critical: { label: "Critical (open)", test: (t) => t.urgency === "critical" && t.status !== "resolved" },
  at_risk: { label: "At risk", test: (t) => t.sla_status === "at_risk" },
  overdue: { label: "Overdue", test: (t) => t.sla_status === "breached" },
  followups: { label: "Merged follow-ups", test: (t) => t.email_count > 1 },
  duplicates: { label: "Had duplicates suppressed", test: (t) => t.duplicate_count > 0 },
  due_soon: { label: "Due within 4 hours", test: (t) => t.status !== "resolved" && t.seconds_left != null && t.seconds_left < 4 * 3600 },
  resolved: { label: "Resolved", test: (t) => t.status === "resolved" },
  bug: { label: "Bug Reports", test: (t) => t.category === "bug" },
  refund: { label: "Refund Requests", test: (t) => t.category === "refund" },
  inquiry: { label: "General Inquiries", test: (t) => t.category === "inquiry" },
  spam: { label: "Spam", test: (t) => t.category === "spam" },
};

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
  // Pointer-based drag & drop (works with mouse, touch and trackpads, unlike native HTML5 drag)
  const [drag, setDrag] = useState(null); // { id, subject, x, y, active, over }
  const justDragged = useRef(false);
  const [offline, setOffline] = useState(false);
  const clockTimer = useRef(null);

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
      if (!clockTimer.current) setClock(m.clock_offset_hours);
      setOffline(false);
    } catch (e) {
      setOffline(true); // shown as a banner, not a toast every 5 seconds
    }
  }, []);

  useEffect(() => {
    refresh();
    const loadModel = () => api.model().then(setModel).catch(() => setTimeout(loadModel, 3000));
    loadModel();
    const poll = setInterval(refresh, 5000);
    const sec = setInterval(() => setTick((x) => x + 1), 1000);
    return () => { clearInterval(poll); clearInterval(sec); };
  }, [refresh]);

  useEffect(() => {
    if (!drag) return undefined;
    const columnAt = (x, y) => document.elementFromPoint(x, y)?.closest("[data-status]")?.dataset.status || null;
    const move = (e) => {
      setDrag((d) => {
        if (!d) return d;
        const active = d.active || Math.hypot(e.clientX - d.startX, e.clientY - d.startY) > 6;
        return { ...d, x: e.clientX, y: e.clientY, active, over: active ? columnAt(e.clientX, e.clientY) : null };
      });
    };
    const up = (e) => {
      setDrag((d) => {
        if (d?.active) {
          justDragged.current = true;
          setTimeout(() => { justDragged.current = false; }, 0);
          const target = columnAt(e.clientX, e.clientY);
          if (target && target !== d.status) moveTo(d.id, target);
        }
        return null;
      });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
  }, [drag?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // live countdown between polls
  const elapsed = (Date.now() - fetchedAt.current) / 1000;
  const live = (t) => (t.seconds_left == null || t.status === "resolved" ? t.seconds_left : t.seconds_left - elapsed);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return tickets.filter((t) =>
      (FILTERS[filter] || FILTERS.all).test(t) &&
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
    try {
      await api.patch(id, { status });
      toast(`Ticket #${id} moved to ${STATUSES.find((s) => s.key === status).label}`, "ok");
    } catch (e) {
      toast(e.message, "error");
    }
    refresh();
  };

  // Slider: update the label instantly, send to the server once dragging pauses.
  const changeClock = (h) => {
    setClock(h);
    clearTimeout(clockTimer.current);
    clockTimer.current = setTimeout(async () => {
      try { await api.setClock(h); } catch (e) { toast(e.message, "error"); }
      clockTimer.current = null;
      refresh();
    }, 250);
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
            <input type="range" min="0" max="48" step="1" value={clock} onChange={(e) => changeClock(+e.target.value)}
              aria-label="Simulated hours ahead" />
          </label>
          {clock > 0 && <button className="ghost" onClick={() => changeClock(0)}>Reset</button>}
          <button className="ghost" onClick={() => setShowSla(true)}>SLA settings</button>
        </div>
      </header>

      {offline && (
        <div className="offline">
          <b>Can’t reach the TriageIQ server.</b> Start it by double-clicking <code>start.bat</code> in the triageiq folder
          (or run the backend command from the README), then this page reconnects by itself.
        </div>
      )}

      <Metrics m={metrics} filter={filter} onFilter={(f) => setFilter(filter === f ? "all" : f)} />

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
        {filter !== "all" && (
          <span className="showing">
            Showing: <b>{FILTERS[filter].label}</b> ({visible.length})
            <button className="ghost small" onClick={() => setFilter("all")} aria-label="Clear filter">✕</button>
          </span>
        )}
        <input className="search" placeholder="Search customer, order ID, subject…" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>

      <main className="board">
        {STATUSES.map((col) => {
          const items = visible.filter((t) => t.status === col.key);
          return (
            <section key={col.key} data-status={col.key}
              className={`column ${drag?.active ? "droppable" : ""} ${drag?.over === col.key ? "over" : ""}`}>
              <h2>{col.label} <span>{items.length}</span></h2>
              <div className="cards">
                {items.length === 0 && <p className="empty">No tickets</p>}
                {items.map((t) => (
                  <article key={t.id}
                    onPointerDown={(e) => {
                      if (e.button !== 0) return;
                      setDrag({ id: t.id, status: t.status, subject: t.subject, startX: e.clientX, startY: e.clientY, x: e.clientX, y: e.clientY, active: false });
                    }}
                    className={`card ${t.sla_status} ${openId === t.id ? "active" : ""} ${drag?.active && drag.id === t.id ? "dragging" : ""}`}
                    onClick={() => { if (!justDragged.current) setOpenId(t.id); }}>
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

      {drag?.active && (
        <div className="drag-ghost" style={{ left: drag.x + 12, top: drag.y + 12 }}>
          #{drag.id} {drag.subject}
          <span>{drag.over ? `→ ${STATUSES.find((s) => s.key === drag.over).label}` : "drop on a column"}</span>
        </div>
      )}

      <div className="toasts">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>)}
      </div>
    </div>
  );
}

function Metrics({ m, filter, onFilter }) {
  if (!m) return <div className="metrics" />;
  // Every tile filters the board; click again to clear.
  const items = [
    ["Open tickets", m.open, "open"],
    ["Critical", m.critical_open, "critical"],
    ["At risk", m.at_risk, "at_risk"],
    ["Overdue", m.breached, "overdue"],
    ["Follow-ups merged", m.follow_ups_merged, "followups"],
    ["Duplicates suppressed", m.duplicates_suppressed, "duplicates"],
    ["Avg time left", m.avg_hours_left != null ? `${m.avg_hours_left}h` : "–", "due_soon"],
    ["Resolved", m.resolved, "resolved"],
  ];
  return (
    <div className="metrics">
      {items.map(([label, val, f]) => (
        <button key={label} title={`Show: ${FILTERS[f].label}`}
          className={`metric ${label === "Overdue" && m.breached ? "alarm" : ""} ${filter === f ? "on" : ""}`}
          onClick={() => onFilter(f)}>
          <span className="val">{val}</span>
          <span className="lbl">{label}{f === "due_soon" ? " · due <4h" : ""}</span>
        </button>
      ))}
    </div>
  );
}
