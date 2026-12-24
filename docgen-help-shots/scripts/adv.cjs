// node adv.cjs "<button text regex>"  : clicks the button on the current step, waits for the step to finish, prints the page
const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  const re = process.argv[2];
  if (re) { await p.locator("main button, main a", { hasText: new RegExp(re) }).first().click(); await p.waitForTimeout(8000);
    for (let i = 0; i < 100; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(5000); }
    await L.go(p, "ws-{ws}", 3500, "main h1"); }
  console.log((await p.locator("main").innerText()).slice(0, +(process.argv[3] || 1500)));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
