const L = require("./lib.cjs");
const OUT = "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out";
async function ask(p, q) {
  const inp = p.locator("aside.as-panel input[aria-label='Your question']");
  await inp.waitFor({ state: "visible" }); await inp.fill(q); await inp.press("Enter");
  await p.waitForTimeout(800);
  await p.waitForFunction(() => { const i = document.querySelector("aside.as-panel input[aria-label='Your question']"); return i && !i.disabled; }, null, { timeout: 300000 });
  await p.waitForTimeout(800);
}
async function open(p, route, user) {
  if (route !== null) await L.go(p, route, 3000, user ? "main" : "body");
  if (!(await p.locator("aside.as-panel").count())) { await p.locator(".as-fab, button", { hasText: /Ask the assistant|^Ask$/ }).first().click(); await p.waitForTimeout(1200); }
  const nw = p.locator("aside.as-panel button", { hasText: /^New$/ });
  if (await nw.count()) { await nw.first().click(); await p.waitForTimeout(600); }
}
async function snap(p, name, opts = {}) {
  await p.mouse.move(2, 2);
  if (opts.top) await p.evaluate(() => { const l = document.querySelector("aside.as-panel .as-log"); if (l) l.scrollTop = 0; });
  if (opts.scroll) await p.evaluate((s) => { const l = document.querySelector("aside.as-panel .as-log"); if (l) l.scrollTop = s; }, opts.scroll);
  if (opts.at !== undefined) await p.evaluate((n) => { const l = document.querySelector("aside.as-panel .as-log"); const m = l.querySelectorAll(".as-msg")[n]; if (m) l.scrollTop = m.offsetTop - l.offsetTop - 8; }, opts.at);
  await p.waitForTimeout(400);
  await p.locator("aside.as-panel").screenshot({ path: `${OUT}/${name}.png` }); console.log("shot", name);
}
module.exports = { ask, open, snap, L };
