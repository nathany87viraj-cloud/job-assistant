// Your checklist ticks, saved in a PRIVATE Vercel Blob file (state.json).
// Behind the same password as the rest of the site (middleware.js covers /api too).
// GET  → { ticks: { key: {done, kind, job_id, label, at} } }
// POST { key, done, kind, job_id, label } → saves one tick.
// Your Mac reads these ticks and updates the tracker (see assistant/dashboard_cmd.py → sync_ticks).
import { get, put } from "@vercel/blob";

const PATH = "state.json";
const KINDS = new Set(["email_done", "action_done"]);   // only things that came from your email are tickable

async function load() {
  const r = await get(PATH, { access: "private", useCache: false });
  if (!r || r.statusCode !== 200) return { state: { ticks: {} }, etag: null };
  const text = await new Response(r.stream).text();
  return { state: JSON.parse(text || '{"ticks":{}}'), etag: r.blob.etag };
}

async function save(state, etag) {
  const opts = { access: "private", contentType: "application/json", addRandomSuffix: false, allowOverwrite: true };
  if (etag) opts.ifMatch = etag;                 // don't overwrite a tick saved a moment ago from another device
  await put(PATH, JSON.stringify(state), opts);
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  try {
    if (req.method === "GET") {
      const { state } = await load();
      return res.status(200).json(state);
    }
    if (req.method === "POST") {
      const b = typeof req.body === "string" ? JSON.parse(req.body) : (req.body || {});
      if (!b.key || typeof b.key !== "string" || b.key.length > 200 || !KINDS.has(b.kind)) {
        return res.status(400).json({ error: "bad tick" });
      }
      for (let attempt = 0; attempt < 3; attempt++) {
        const { state, etag } = await load();
        state.ticks = state.ticks || {};
        if (b.done) {
          state.ticks[b.key] = { done: true, kind: b.kind, job_id: String(b.job_id || "").slice(0, 40),
                                 label: String(b.label || "").slice(0, 200), at: new Date().toISOString() };
        } else {
          delete state.ticks[b.key];
        }
        try { await save(state, etag); return res.status(200).json(state); }
        catch (e) { if (attempt === 2) throw e; }
      }
    }
    res.setHeader("Allow", "GET, POST");
    return res.status(405).json({ error: "method not allowed" });
  } catch (e) {
    return res.status(500).json({ error: "storage error" });
  }
}
