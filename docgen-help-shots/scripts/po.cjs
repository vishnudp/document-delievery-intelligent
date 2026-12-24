const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 900 }, 1);
  await L.go(p, "organisation/delivery", 4000, "main h2");
  await p.locator("main button", { hasText: "Collapse all" }).click(); await p.waitForTimeout(800);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h2")].map(e => e.textContent.trim()).join("\n")));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch(e => { console.error(e); process.exit(1); });
