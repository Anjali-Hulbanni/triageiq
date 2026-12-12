export const STATUSES = [
  { key: "new", label: "New" },
  { key: "draft_ready", label: "Draft Ready" },
  { key: "ticket_created", label: "Ticket Created" },
  { key: "resolved", label: "Resolved" },
];
export const CATEGORY_LABEL = { bug: "Bug Report", refund: "Refund Request", inquiry: "General Inquiry", spam: "Spam" };
export const URGENCIES = ["low", "medium", "high", "critical"];

export function fmtLeft(seconds) {
  if (seconds == null) return "No SLA";
  const neg = seconds < 0;
  let s = Math.abs(Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  s = s % 60;
  const txt = h > 0 ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m ${String(s).padStart(2, "0")}s`;
  return neg ? `Overdue ${txt}` : `${txt} left`;
}

export function fmtTime(ts) {
  return new Date(ts * 1000).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function UrgencyBadge({ level }) {
  return <span className={`badge urg-${level}`}>{level}</span>;
}

export function CategoryBadge({ category, confidence }) {
  return (
    <span className={`badge cat-${category}`}>
      {CATEGORY_LABEL[category]}
      {confidence != null && <b> {Math.round(confidence * 100)}%</b>}
    </span>
  );
}

export function SlaPill({ status, secondsLeft }) {
  const label = { on_track: "On track", at_risk: "At risk", breached: "Breached", met: "SLA met", missed: "SLA missed", none: "" }[status];
  return (
    <span className={`sla sla-${status}`}>
      {status === "met" || status === "missed" || status === "none" ? label || "No SLA" : `${label} · ${fmtLeft(secondsLeft)}`}
    </span>
  );
}

export function SentimentDot({ sentiment }) {
  return <span className={`senti senti-${sentiment}`}>{sentiment}</span>;
}
