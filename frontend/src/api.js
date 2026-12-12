async function req(path, opts = {}) {
  const res = await fetch(`/api${path}`, {
    headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

const json = (method, body) => ({ method, body: JSON.stringify(body) });

export const api = {
  tickets: () => req("/tickets"),
  ticket: (id) => req(`/tickets/${id}`),
  patch: (id, body) => req(`/tickets/${id}`, json("PATCH", body)),
  draft: (id) => req(`/tickets/${id}/draft`, { method: "POST" }),
  metrics: () => req("/metrics"),
  model: () => req("/model"),
  sample: () => req("/sample", { method: "POST" }),
  reset: () => req("/reset", { method: "POST" }),
  paste: (body) => req("/ingest/paste", json("POST", body)),
  upload: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return req("/ingest/file", { method: "POST", body: fd });
  },
  slaConfig: () => req("/sla-config"),
  saveSla: (cfg) => req("/sla-config", json("PUT", cfg)),
  setClock: (offset_hours) => req("/clock", json("POST", { offset_hours })),
};
