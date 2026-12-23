const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 900 }, 1);
  const fresh = async (open) => {
    await L.go(p, "organisation/delivery", 4000, "main h2");
    await p.locator("main button", { hasText: "Collapse all" }).click(); await p.waitForTimeout(500);
    for (const t of open) { await p.locator("main h2 button", { hasText: t }).click(); await p.waitForTimeout(1200); }
    await p.evaluate(() => { for (const h of document.querySelectorAll("main h2")) h.closest("section, details, div.collapsible, div")?.setAttribute("data-sec", h.textContent.trim().split(/[0-9]|by level/)[0].trim()); });
  };
  await fresh(["Business units and departments"]);
  await p.evaluate(() => { const f = [...document.querySelectorAll("main form")].find(f => /Name of the unit|unit/i.test(f.innerHTML)); f && f.setAttribute("data-unit", 1); });
  await L.shoot(p, "d11-organisation", { clip: { from: ["main h2", "Settings that projects inherit"], to: ["main [data-sec='Business units and departments']"], pad: 14, padB: 20 },
    marks: [{ sel: "main h2", text: "Settings that projects inherit", n: 1, pad: 3 }, { sel: "main h2", text: "Business units and departments", n: 2, pad: 3 }, { sel: "main [data-unit]", n: 3, pad: 3, wide: true }] });
  await fresh(["Maturity across projects"]);
  await L.shoot(p, "d31-maturity-compare", { clip: { from: ["main [data-sec='Maturity across projects']"], to: ["main [data-sec='Maturity across projects']"], pad: 20, padB: 20 },
    marks: [{ sel: "main h2", text: "Maturity across projects", n: 1, pad: 3 }] });
  await fresh(["Portfolio"]);
  await L.shoot(p, "d31-portfolio", { clip: { from: ["main [data-sec='Portfolio']"], to: ["main [data-sec='Portfolio']"], pad: 20, padB: 20 } });
  await fresh(["Workflow designer", "Integrations", "Rates of the organisation"]);
  await L.shoot(p, "d32-designer", { clip: { from: ["main [data-sec='Workflow designer']"], to: ["main [data-sec='Rates of the organisation']"], pad: 20, padB: 20 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
