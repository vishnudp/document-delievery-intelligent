const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  for (let i = 0; i < 100; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(5000); }
  await p.waitForTimeout(2000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log((await p.locator("main").innerText()).slice(0, 2500));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
