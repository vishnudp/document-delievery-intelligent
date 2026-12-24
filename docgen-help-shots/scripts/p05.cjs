const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main button", { hasText: "Run readiness check" }).click();
  for (let i = 0; i < 60; i++) { await p.waitForTimeout(3000); const t = await p.locator("main").innerText(); if (/Approve|Continue|Next step|failed|Ready to start/i.test(t) && !/Checking/i.test(t)) break; }
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log((await p.locator("main").innerText()).slice(0, 1500));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
