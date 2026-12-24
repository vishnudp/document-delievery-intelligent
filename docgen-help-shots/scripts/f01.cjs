const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main label", { hasText: /^Features/ }).locator("textarea").first().fill("Event Hub\nAI Tutor\nLeaderboard for departments").catch(async () => { await p.locator("main textarea").last().fill("Event Hub\nAI Tutor\nLeaderboard for departments"); });
  await p.waitForTimeout(2500);
  await p.locator("main button", { hasText: /Save import/ }).click(); await p.waitForTimeout(6000);
  for (let i = 0; i < 40; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(3000); }
  console.log((await p.locator("main").innerText()).slice(0, 2500));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
