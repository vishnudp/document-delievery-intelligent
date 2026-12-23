const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/overview", 4000);
  const sel = p.locator("main select", { has: p.locator("option", { hasText: "The whole project" }) }).first();
  const opts = await sel.locator("option").allTextContents(); console.log(opts);
  const q = opts.find((o) => o.includes("Q4 2026")); if (q) await sel.selectOption({ label: q });
  await p.locator("main button", { hasText: /^Forecast$/ }).click(); await p.waitForTimeout(4000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h2, main h3, main button, main input, main select, main label")].map(e => e.tagName + ": " + (e.textContent || e.placeholder || "").trim().slice(0, 70)).join("\n")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
