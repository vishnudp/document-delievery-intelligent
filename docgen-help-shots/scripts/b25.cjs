const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/agile", 3000);
  await L.shoot(p, "d28-maturity", { clip: { from: ["main h2", "Delivery maturity"], to: ["main button", "Assess now"], pad: 30, padB: 30 } });
  await p.waitForTimeout(12000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
