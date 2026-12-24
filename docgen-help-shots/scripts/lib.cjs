const { chromium } = require("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/playwright/node_modules/playwright-core");
const fs = require("fs");
const BASE = process.env.BASE || "http://localhost:5191";
const OUT = "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out";
const WS = process.env.WS ? process.env.WS : fs.existsSync(__dirname + "/ws.txt") ? fs.readFileSync(__dirname + "/ws.txt", "utf8").trim() : "";
let browser; const ctxs = {};
async function page(user, vp, scale) {
  const key = `${user}|${vp.width}|${scale}`;
  if (!browser) browser = await chromium.launch({ executablePath: "/home/vishnu/.cache/ms-playwright/chromium-1148/chrome-linux/chrome" });
  if (!ctxs[key]) {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: scale });
    const p = await ctx.newPage();
    p.errs = [];
    p.on("pageerror", (e) => p.errs.push(String(e)));
    p.on("response", (x) => { if (x.status() >= 500) p.errs.push(x.status() + " " + x.url()); });
    await p.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    if (user) { const r = await p.request.post(BASE + "/api/auth/login", { data: { user, password: "Demo-pass-2026" } });
      if (r.status() !== 200) throw new Error("login " + user + " " + r.status()); }
    await p.reload({ waitUntil: "domcontentloaded" }); await p.waitForTimeout(1500);
    ctxs[key] = p;
  }
  return ctxs[key];
}
async function mark(p, marks, rootSel) {
  await p.evaluate(([marks, rootSel]) => {
    document.querySelectorAll(".__mk").forEach((e) => e.remove());
    const host = rootSel ? document.querySelector(rootSel) : document.body;
    const hr = rootSel ? host.getBoundingClientRect() : { left: -scrollX, top: -scrollY };
    const find = (m) => {
      let root = document;
      if (m.within) root = [...document.querySelectorAll(m.within.sel)].find((e) => !m.within.text || e.textContent.includes(m.within.text)) || document;
      if (m.in) { const h = [...document.querySelectorAll("h1,h2,h3,h4")].find((e) => e.textContent.trim() === m.in); if (h) root = h.closest("section,details,.panel,dialog") || h.parentElement; }
      if (m.re) {
        const re = new RegExp(m.re);
        const all = [...root.querySelectorAll(m.sel && m.sel !== "main *" ? m.sel : "*")].filter((e) => re.test(e.textContent.trim()) && [...e.children].every((c) => !re.test(c.textContent.trim())));
        all.sort((a, b) => parseFloat(getComputedStyle(b).fontSize) - parseFloat(getComputedStyle(a).fontSize));
        return all[m.nth || 0];
      }
      if (m.sel) {
        let all = [...root.querySelectorAll(m.sel)]; if (m.text) { const ex = all.filter((e) => e.textContent.trim() === m.text); all = ex.length ? ex : all.filter((e) => e.textContent.trim().includes(m.text)); }
        return all[m.nth || 0];
      }
      const all = [...root.querySelectorAll("button,a,label,th,h1,h2,h3,h4,span,div,td,li,select,input,p,summary")]
        .filter((e) => e.textContent.trim() === m.text || (e.value && e.value === m.text));
      return all[m.nth || 0];
    };
    for (const m of marks) {
      let el = find(m); for (let i = 0; el && i < (m.up || 0); i++) el = el.parentElement;
      if (el && m.to) { let e2 = find(Object.assign({}, m, m.to, { to: null, up: 0 })); for (let i = 0; e2 && i < (m.to.up || 0); i++) e2 = e2.parentElement; if (e2) { const a = el.getBoundingClientRect(), b = e2.getBoundingClientRect(); const L0 = Math.min(a.left, b.left), T0 = Math.min(a.top, b.top);
        el = { getBoundingClientRect: () => ({ left: L0, top: T0, width: Math.max(a.right, b.right) - L0, height: Math.max(a.bottom, b.bottom) - T0 }), tagName: "X" }; } }
      if (!el) { console.log("MARK MISSING " + JSON.stringify(m)); continue; }
      let r = el.getBoundingClientRect(); const pad = m.pad ?? 4;
      if (!m.wide && /^(P|H1|H2|H3|H4|DIV|LI|TH|TD|SUMMARY|LABEL)$/.test(el.tagName)) { const rg = document.createRange(); rg.selectNodeContents(el); const t = rg.getBoundingClientRect(); if (t.width > 0 && t.width < r.width) r = { left: t.left, top: Math.min(t.top, r.top), width: t.width, height: Math.max(t.height, r.height) }; }
      const x = r.left - hr.left - pad, y = r.top - hr.top - pad, w = r.width + 2 * pad, h = r.height + 2 * pad;
      const box = document.createElement("div"); box.className = "__mk";
      Object.assign(box.style, { position: "absolute", left: x + "px", top: y + "px", width: w + "px", height: h + "px",
        border: "2px solid #d54f18", borderRadius: "6px", zIndex: 99998, pointerEvents: "none", boxSizing: "border-box" });
      host.appendChild(box);
      if (m.n) {
        const c = document.createElement("div"); c.className = "__mk"; c.textContent = m.n;
        const cx = m.side === "right" ? x + w + 12 : m.side === "top" ? x + 14 : (m.side === "bottom" || m.side === "above") ? x + w / 2 : Math.max(15, x - 12), cy = m.side === "top" ? y : m.side === "bottom" ? y + h + 4 : m.side === "above" ? y - 17 : y + h / 2;
        Object.assign(c.style, { position: "absolute", left: cx - 13 + "px", top: cy - 13 + "px", width: "26px", height: "26px",
          borderRadius: "50%", background: "#d54f18", color: "#fff", font: "700 15px/26px system-ui,sans-serif", textAlign: "center",
          boxShadow: "0 0 0 2px #fff", zIndex: 99999, pointerEvents: "none" });
        host.appendChild(c);
      }
    }
  }, [marks, rootSel || null]);
}
// clip: { from, to, pad, padB, toTop, max } | { el: [sel, text], above, below } | "full" ; opts.element: screenshot one element (dialogs)
async function shoot(p, name, opts = {}) {
  if (!opts.fab) await p.addStyleTag({ content: ".as-fab{display:none!important}" });
  if (opts.pre) await opts.pre(p);
  await p.mouse.move(2, 2);
  await p.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
  if (opts.after) await opts.after(p);
  await p.waitForTimeout(opts.wait ?? 600);
  if (opts.marks) await mark(p, opts.marks, opts.element);
  const file = `${OUT}/${name}.png`;
  if (opts.element) { if (opts.marks) await p.evaluate((s) => { const d = document.querySelector(s); if (getComputedStyle(d).position === "static") d.style.position = "relative"; }, opts.element);
    await p.locator(opts.element).first().screenshot({ path: file }); }
  else if (opts.clip === "full") await p.screenshot({ path: file, fullPage: true });
  else if (opts.clip) {
    const box = await p.evaluate((c) => {
      const pick = (s) => { if (!s) return null; const [sel, txt] = Array.isArray(s) ? s : [s, null];
        const all = [...document.querySelectorAll(sel)]; return txt ? (all.find((e) => e.textContent.trim() === txt) || all.find((e) => e.textContent.trim().startsWith(txt))) : all[0]; };
      if (c.el) { const [sel, txt] = c.el; const e = [...document.querySelectorAll(sel)].find((x) => !txt || x.textContent.includes(txt)); if (!e) return null;
        const r = e.getBoundingClientRect(); return { x: 0, y: Math.max(0, r.top + scrollY - (c.above ?? 24)), width: document.documentElement.clientWidth, height: r.height + (c.above ?? 24) + (c.below ?? 24) }; }
      const a = pick(c.from), b = pick(c.to) || a; if (!a) return null;
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(); const pad = c.pad ?? 24;
      const top = Math.max(0, ra.top + scrollY - pad), bottom = (c.toTop ? rb.top - (c.padB ?? 12) : rb.bottom + (c.padB ?? pad)) + scrollY;
      return { x: 0, y: top, width: document.documentElement.clientWidth, height: Math.min(bottom - top, c.max || 4000) };
    }, opts.clip);
    if (!box) { console.log("CLIP MISSING", name, JSON.stringify(opts.clip)); await p.screenshot({ path: file }); }
    else await p.screenshot({ path: file, clip: box, fullPage: true });
  } else await p.screenshot({ path: file });
  await p.evaluate(() => document.querySelectorAll(".__mk").forEach((e) => e.remove()));
  console.log("shot", name, p.errs.length ? p.errs.splice(0) : "");
}
async function go(p, hash, wait = 2500, ready = "main h2") {
  const u = BASE + "/#" + hash.replace("{ws}", WS); await p.goto(u, { waitUntil: "domcontentloaded" }); await p.reload({ waitUntil: "domcontentloaded" });
  if (ready) await p.locator(ready).first().waitFor({ timeout: 60000 }).catch(() => console.log("NOT READY", hash));
  await p.waitForTimeout(wait); if (p.url() !== u) console.log("ROUTE", hash, "->", p.url());
}
async function done() { if (browser) await browser.close(); }
module.exports = { page, mark, shoot, go, done, WS, BASE };
