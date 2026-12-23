// 11b: what Playwright does for Event Hub, five marks; then saved
const L = require("./lib.cjs");
module.exports.open = async (p) => {
  await L.go(p, "ws-{ws}/pipeline", 3500, "main h1");
  await p.locator("button", { hasText: /User Manual and Gap Analysis with Playw/ }).first().click(); await p.waitForTimeout(2500);
  await p.evaluate(() => document.querySelectorAll("main details").forEach((d) => d.open = true)); await p.waitForTimeout(1200);
};
if (require.main === module) (async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await module.exports.open(p);
  const use = p.getByRole("checkbox", { name: /Use Playwright for this feature/ }); if (!(await use.isChecked())) await use.check(); await p.waitForTimeout(800);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main input[type=checkbox]")].map((e) => (e.closest("label")?.textContent || "?").trim().slice(0, 50) + (e.checked ? "[x]" : "")).join(" | ")));
  const ta = p.locator("main textarea").first(); await ta.fill("/app/event-hub/");
  await p.evaluate(() => { const m = document.querySelector("main"); const head = (re) => [...m.querySelectorAll("h3,h4,h5,legend,strong,p,span,div")].find((e) => re.test(e.textContent.trim()) && e.children.length === 0);
    const grp = (re) => { const h = head(re); if (!h) return null; let g = h.parentElement; while (g && g.querySelectorAll("input").length < 1) g = g.parentElement; return g; };
    grp(/^1\. This feature$/)?.setAttribute("data-w1", 1); grp(/^2\. What for$/)?.setAttribute("data-w2", 1); head(/^3\. Portal and role$/)?.setAttribute("data-w3", 1); [...m.querySelectorAll("main input[type=checkbox]")].find((e) => /Web portal as/.test(e.closest("label")?.textContent || ""))?.closest("label").setAttribute("data-w3b", 1);
    m.querySelector("textarea").setAttribute("data-w4", 1); });
  await L.shoot(p, "11b-setup", { clip: { from: ["main summary", "What Playwright does for this feature"], to: ["main button", "Save"], pad: 12, padB: 30 }, after: async (p) => p.mouse.move(1470, 940),
    marks: [{ sel: "[data-w1]", n: 1, pad: 3 }, { sel: "[data-w2]", n: 2, pad: 3 }, { sel: "[data-w3]", to: { sel: "[data-w3b]" }, n: 3, pad: 3 }, { sel: "[data-w4]", n: 4, pad: 3 }, { sel: "main button", text: "Save", n: 5, pad: 3 }] });
  await p.locator("main button[type=submit]", { hasText: /^Save$/ }).first().click(); await p.waitForTimeout(2000);
  console.log(await p.evaluate(() => document.querySelector("main").innerText.slice(0, 2500)));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
