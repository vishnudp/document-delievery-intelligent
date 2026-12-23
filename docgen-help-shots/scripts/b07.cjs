const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/plan", 3000);
  const q = p.locator("main select", { has: p.locator("option", { hasText: "All quarters" }) }).first();
  await q.selectOption({ label: "Q4 2026" }); await p.waitForTimeout(2000);
  await L.shoot(p, "d14a-plan", { clip: { from: ["main summary", "How the plan and estimation work"], to: ["main h3", "Sprint 1"], pad: 20, toTop: true, padB: 30 },
    marks: [{ sel: "main summary", text: "How the plan and estimation work", n: 1, pad: 3 }, { sel: "main button", text: "By quarter and sprint", n: 2, pad: 3, to: { sel: "main button", text: "Estimation" } },
      { sel: "main select", nth: 0, up: 1, n: 3, pad: 4, wide: true }, { sel: "main h2", re: "^Q4 2026", n: 4, pad: 4, up: 1, wide: true }, { sel: "main th", text: "Epic", up: 3, n: 5, pad: 3, wide: true }] });
  const s3 = p.locator("main h3", { hasText: "Sprint 3" }).first(); await s3.scrollIntoViewIfNeeded();
  await p.evaluate(() => { const h = [...document.querySelectorAll("main h3")].find((e) => e.textContent.trim().startsWith("Sprint 3")); let c = h.parentElement; while (c && !c.querySelector("table")) c = c.parentElement; c.setAttribute("data-s3", "1"); });
  const W = { sel: "[data-s3]" };
  await L.shoot(p, "d14b-sprint", { clip: { from: ["main h3", "Sprint 3"], to: ["main td", "DDMD-25 story Search services"], pad: 20, padB: 24 },
    marks: [{ within: W, re: "^Committed: \\d+ of 120 h", up: 2, wide: true, n: 1, pad: 3 }, { sel: "[data-s3] button.di-twist", n: 2, pad: 3 },
      { within: W, re: "^18\\s*Σ$", n: 3, pad: 3, side: "right" }, { sel: "[data-s3] .pill", text: "unplanned", n: 4, pad: 3, side: "right" }, { sel: "[data-s3] .pill", text: "Parts below size", n: 5, pad: 3, side: "above" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
