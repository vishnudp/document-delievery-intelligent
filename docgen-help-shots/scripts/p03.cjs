const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/features", 3500, "main h1");
  const q = p.locator("main select", { has: p.locator("option", { hasText: "All quarters" }) }).first();
  await q.selectOption({ label: "Q7 (0)" }); await p.waitForTimeout(1500);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main select")].find(s => [...s.options].some(o => o.text === "All quarters")); s.setAttribute("data-q", 1); });
  await p.evaluate(() => { const l = [...document.querySelectorAll("main a, main button")].find(e => /Jira has/.test(e.textContent)); l.setAttribute("data-jl", 1); });
  await L.shoot(p, "02b-quarters", { clip: { from: ["main h1"], to: ["main [data-jl]"], pad: 30, padB: 30 },
    marks: [{ sel: "main [data-q]", n: 1, pad: 3 }, { sel: "main [data-jl]", n: 2, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: "Features from Jira" }).click(); await p.waitForTimeout(3000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main label, main input[type=checkbox], main button")].filter(e => e.offsetParent).map(e => e.tagName + " | " + (e.getAttribute("aria-label") || e.textContent).trim().slice(0, 60)).join("\n")));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
