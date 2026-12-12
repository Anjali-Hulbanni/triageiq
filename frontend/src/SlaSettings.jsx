import { useEffect, useState } from "react";
import { api } from "./api.js";
import { CATEGORY_LABEL, URGENCIES } from "./ui.jsx";

export default function SlaSettings({ onClose, toast }) {
  const [cfg, setCfg] = useState(null);

  useEffect(() => { api.slaConfig().then(setCfg); }, []);

  const set = (cat, lvl, v) => setCfg({ ...cfg, [cat]: { ...cfg[cat], [lvl]: v === "" ? null : Number(v) } });

  const save = async () => {
    try {
      const r = await api.saveSla(cfg);
      toast(`SLA targets saved: ${r.tickets_updated} open ticket deadline${r.tickets_updated === 1 ? "" : "s"} updated`, "ok");
      onClose();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>SLA resolution targets (hours)</h2>
        <p>Deadline = first email time + hours for the ticket’s category and urgency. Leave empty for no SLA.</p>
        {cfg && (
          <table>
            <thead><tr><th>Category</th>{URGENCIES.slice().reverse().map((u) => <th key={u}>{u}</th>)}</tr></thead>
            <tbody>
              {Object.keys(CATEGORY_LABEL).map((cat) => (
                <tr key={cat}>
                  <td>{CATEGORY_LABEL[cat]}</td>
                  {URGENCIES.slice().reverse().map((u) => (
                    <td key={u}><input type="number" min="1" value={cfg[cat]?.[u] ?? ""} onChange={(e) => set(cat, u, e.target.value)} /></td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="row end">
          <button className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary" onClick={save}>Save</button>
        </div>
      </div>
    </div>
  );
}
