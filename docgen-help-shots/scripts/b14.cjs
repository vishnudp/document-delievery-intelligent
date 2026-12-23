const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.locator("main button", { hasText: /^View$/ }).first().click(); await p.waitForTimeout(2500);
  await p.evaluate(() => { const t = [...document.querySelectorAll("main table")].find(t => /What changes or is wrong/.test(t.textContent)); t && t.setAttribute("data-pv", 1); });
  await L.shoot(p, "d18-import", { clip: { from: ["main h2", "Upload a spreadsheet"], to: ["main [data-pv]"], pad: 30, padB: 20 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
