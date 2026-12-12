import { useRef, useState } from "react";
import { api } from "./api.js";

// Demo helpers: both target the sample inbox's "Charged twice for ORD-45821" thread.
const EXAMPLE_FOLLOW_UP = `From: Priya Sharma <priya.sharma@gmail.com>
Subject: Where is my money??

It has been two days since you double charged me on order 45821 and nobody has replied. I need this sorted today.`;

const EXAMPLE_DUPLICATE = `From: Priya Sharma <priya.sharma.work@gmail.com>
Subject: Fwd: Charged twice for ORD-45821

Hi, I was charged twice for ORD-45821 (Rs 2,499 x 2). Please refund the duplicate payment.`;

export default function IngestPanel({ onDone, onError, onReset }) {
  const [tab, setTab] = useState("paste");
  const [raw, setRaw] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef();

  const run = async (fn) => {
    setBusy(true);
    try { onDone(await fn()); } catch (e) { onError(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="ingest">
      <div className="ingest-actions">
        <button className="primary" disabled={busy} onClick={() => run(api.sample)}>
          {busy ? "Working…" : "Load Sample Inbox"}
        </button>
        <div className="tabs">
          <button className={tab === "paste" ? "on" : ""} onClick={() => setTab("paste")}>Paste email</button>
          <button className={tab === "upload" ? "on" : ""} onClick={() => setTab("upload")}>Upload CSV / JSON</button>
        </div>
        <button className="ghost" onClick={onReset}>Clear board</button>
      </div>

      {tab === "paste" && (
        <div className="paste">
          <textarea rows={4} value={raw} onChange={(e) => setRaw(e.target.value)}
            placeholder={"Paste an email. Optional header lines:\nFrom: Name <email>\nSubject: …\n\nBody text…"} />
          <div className="paste-actions">
            <button className="primary" disabled={busy || !raw.trim()} onClick={() => run(async () => { const r = await api.paste({ raw }); setRaw(""); return r; })}>
              Triage email
            </button>
            <button className="ghost" onClick={() => setRaw(EXAMPLE_FOLLOW_UP)}>Fill example follow-up</button>
            <button className="ghost" onClick={() => setRaw(EXAMPLE_DUPLICATE)}>Fill example duplicate</button>
          </div>
        </div>
      )}

      {tab === "upload" && (
        <div className="upload">
          <input ref={fileRef} type="file" accept=".csv,.json" onChange={(e) => {
            const f = e.target.files[0];
            if (f) run(() => api.upload(f));
            e.target.value = "";
          }} />
          <p>CSV columns or JSON fields: <code>from_name, from_email, subject, body, received_at</code> (only <code>body</code> is required).</p>
        </div>
      )}
    </div>
  );
}
