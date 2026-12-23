// make a new version of the manual (crawl again)
const L = require("./lib.cjs"); const G = require("./g05.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await G.open(p);
  await p.locator("main button", { hasText: /^User Manual\/Gap Analysis with Playwright$/ }).first().click(); await p.waitForTimeout(1000);
  await p.locator("main button", { hasText: /^Open the portal and make a new version$/ }).first().click();
  for (let i = 0; i < 40; i++) { await p.waitForTimeout(6000); const t = await p.evaluate(() => document.querySelector("main").innerText); if (/Version [23]/.test(t) && !/Opening|Reading the|Stop/.test(t.slice(0, 1500))) { console.log(t.slice(0, 2600)); break; } }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
