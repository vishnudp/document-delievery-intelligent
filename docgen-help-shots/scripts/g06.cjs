// 11c: the tab and its button; then the manual is made
const L = require("./lib.cjs"); const G = require("./g05.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await G.open(p);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main summary")].find((x) => /What Playwright does/.test(x.textContent)); if (s) s.closest("details").open = false; });
  await p.locator("main button", { hasText: /^User Manual\/Gap Analysis with Playwright$/ }).first().click(); await p.waitForTimeout(1000);
  await L.shoot(p, "11c-add", { clip: { from: ["main h1", "User Manual and Gap Analysis with Playwright"], to: ["main summary", "What Playwright does for this feature"], pad: 60, padB: 16 }, after: async (p) => p.mouse.move(1470, 940),
    marks: [{ sel: "main button", text: "User Manual/Gap Analysis with Playwright", n: 1, pad: 3, side: "right" }, { sel: "main button", text: "Add User Manual/Gap Analysis", n: 2, pad: 3 }] });
  if (process.env.RUN) {
    await p.locator("main button", { hasText: /^Add User Manual\/Gap Analysis$/ }).first().click();
    for (let i = 0; i < 40; i++) { await p.waitForTimeout(6000); const t = await p.evaluate(() => document.querySelector("main").innerText); if (!/Opening|Reading|working|Stop/i.test(t.slice(0, 3000)) || /Version \d/.test(t)) { console.log(t.slice(0, 2500)); break; } if (i % 5 === 0) console.log("..", t.match(/\d+ of \d+[^\n]*/)?.[0] || ""); }
  }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
