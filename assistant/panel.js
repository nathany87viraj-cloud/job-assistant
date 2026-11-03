// Apply Assistant chat — docked on the right of every page in the automated Chrome.
// Lives in a closed shadow DOM so the job site can't see or restyle it, and the form-filler ignores it.
// Talks to the tool through window.__jaBridge (a Playwright binding: no network, works on every site).
(() => {
  if (window.top !== window || window.__jaPanel || typeof window.__jaBridge !== "function") return;
  window.__jaPanel = true;
  const start = () => {
    if (!document.documentElement) return setTimeout(start, 50);
    const host = document.createElement("div");
    host.setAttribute("data-ja-panel", "1");
    host.style.cssText = "all:initial; position:fixed; top:0; right:0; height:100vh; z-index:2147483647;";
    const root = host.attachShadow({mode: "closed"});
    root.innerHTML = `
<style>
  :host { all: initial; }
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  .wrap { width: 340px; height: 100vh; display: flex; flex-direction: column; background: #fff; color: #14181f;
    border-left: 1px solid #d9dde3; box-shadow: -6px 0 18px rgba(0,0,0,.12); font-size: 13px; line-height: 1.4; transition: opacity .2s; }
  .wrap.busy { opacity: .82; }
  .wrap.mini { width: 44px; }
  .wrap.mini .body, .wrap.mini .foot, .wrap.mini .title { display: none; }
  .head { display: flex; align-items: center; gap: 8px; padding: 10px 10px 10px 12px; background: #1f3864; color: #fff; }
  .title { font-weight: 600; flex: 1; }
  .state { font-size: 11px; opacity: .85; }
  .tog { all: unset; cursor: pointer; width: 22px; text-align: center; font-size: 16px; color: #fff; }
  .body { flex: 1; overflow-y: auto; padding: 10px; display: flex; flex-direction: column; gap: 6px; background: #fafbfc; }
  .m { max-width: 95%; padding: 7px 10px; border-radius: 12px; white-space: pre-wrap; word-wrap: break-word; background: #eef0f3; align-self: flex-start; }
  .m.you { background: #1f3864; color: #fff; align-self: flex-end; }
  .m.success { background: #e5f4ec; color: #1d6b40; }
  .m.warn { background: #fcf1de; color: #7a4a00; }
  .m.error { background: #fde9e7; color: #a11d13; }
  .m.system { background: none; color: #6b7380; font-size: 11px; align-self: center; text-align: center; }
  .m.job { align-self: stretch; max-width: 100%; background: #e3e9f5; font-weight: 600; border-radius: 8px; margin-top: 6px; }
  .m.ask { background: #fff; border: 1.5px solid #1f3864; font-weight: 600; }
  .m.queue { align-self: stretch; max-width: 100%; }
  .m.queue ol { margin: 4px 0 0; padding-left: 28px; max-height: 150px; overflow-y: auto; }
  .ok { color: #1d7a46; font-weight: 700; } .no { color: #b42318; font-weight: 700; } .na { color: #8a929e; }
  .foot { border-top: 1px solid #e2e5ea; padding: 8px; display: flex; flex-direction: column; gap: 6px; background: #fff; }
  .choices { display: flex; flex-wrap: wrap; gap: 5px; }
  .choices button { all: unset; cursor: pointer; flex: 1 1 auto; text-align: center; padding: 7px 10px; border-radius: 8px;
    border: 1px solid #d0d5dc; background: #fff; color: #14181f; font-size: 13px; }
  .choices button:first-child { background: #1f3864; border-color: #1f3864; color: #fff; font-weight: 600; }
  .choices button:disabled { opacity: .5; }
  .hint { color: #6b7380; font-size: 11px; }
</style>
<div class="wrap" id="w">
  <div class="head"><span class="title">Apply Assistant</span><span class="state" id="st">…</span>
    <button class="tog" id="tog" title="Hide / show">⟩</button></div>
  <div class="body" id="body"></div>
  <div class="foot"><div class="choices" id="ch"></div><div class="hint" id="hint">I'll ask here when I need you.</div></div>
</div>`;
    document.documentElement.appendChild(host);
    const $ = (id) => root.getElementById(id);
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
    let seen = -1, qid = null, busy = false;
    let mini = false;
    try { mini = sessionStorage.getItem("jaMini") === "1"; } catch (e) {}
    const setMini = (v) => { mini = v; $("w").classList.toggle("mini", v); $("tog").textContent = v ? "⟨" : "⟩";
      try { sessionStorage.setItem("jaMini", v ? "1" : "0"); } catch (e) {} };
    setMini(mini);
    $("tog").addEventListener("click", () => setMini(!mini));

    const add = (ev) => {
      const b = $("body"), near = b.scrollHeight - b.scrollTop - b.clientHeight < 60;
      const last = b.lastElementChild;
      if (ev.kind === "warn" && ev.text.startsWith("•") && last && last.dataset.kind === "warn") { last.textContent += "\n" + ev.text; if (near) b.scrollTop = b.scrollHeight; return; }
      if (ev.kind === "bot" && last && last.dataset.kind === "bot") { last.textContent += "\n" + ev.text; if (near) b.scrollTop = b.scrollHeight; return; }
      const el = document.createElement("div");
      el.className = "m " + ev.kind; el.dataset.kind = ev.kind;
      if (ev.kind === "queue") {
        el.innerHTML = `<b>${esc(ev.text)}</b><ol>${(ev.jobs || []).map(j => `<li><span class="${j.account === "have" ? "ok" : j.account === "create" ? "no" : "na"}">${
          j.account === "have" ? "✓" : j.account === "create" ? "✗" : "–"}</span> <b>${esc(j.company)}</b> — ${esc(j.role)}</li>`).join("")}</ol>`;
      } else {
        el.textContent = ev.kind === "ask" ? "👉 " + ev.text : ev.text;
      }
      b.appendChild(el);
      if (near || ev.kind === "ask" || ev.kind === "job") b.scrollTop = b.scrollHeight;
    };
    const showAsk = (p) => {
      const c = $("ch");
      if (!p) { if (qid !== null) c.innerHTML = ""; qid = null; $("hint").textContent = "Working… I'll ask here when I need you."; return; }
      if (p.id === qid) return;
      qid = p.id;
      c.innerHTML = p.choices.map(x => `<button data-v="${esc(x.value)}">${esc(x.label)}</button>`).join("");
      $("hint").textContent = "Waiting for you.";
      if (mini) setMini(false);                              // pop open when I need you
    };
    $("ch").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b || qid === null) return;
      root.querySelectorAll("#ch button").forEach(x => x.disabled = true);
      window.__jaBridge({op: "answer", qid, value: b.dataset.v});
    });

    const poll = async () => {
      if (busy) return; busy = true;
      try {
        const s = await window.__jaBridge({op: "state", since: seen});
        if (seen < 0) seen = s.start;
        (s.events || []).forEach(add); seen += (s.events || []).length;
        showAsk(s.pending);
        const waiting = !!s.pending;
        $("st").textContent = waiting ? "waiting for you" : s.running ? "working…" : "idle";
        // While I'm filling the form, clicks pass straight through the panel to the page.
        $("w").classList.toggle("busy", !waiting);
        host.style.pointerEvents = waiting ? "auto" : "none";
        $("tog").style.pointerEvents = "auto";
      } catch (e) { /* tool busy or page closing — try again */ }
      busy = false;
    };
    setInterval(poll, 600); poll();
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
