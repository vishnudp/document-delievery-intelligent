const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  if (/Parse and resolve/.test(await p.locator("main h1").first().innerText()) && await p.locator("main button", { hasText: "Look up features in Jira" }).count()) {
    await p.locator("main button", { hasText: "Look up features in Jira" }).click(); await p.waitForTimeout(6000);
    for (let i = 0; i < 40; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(3000); }
    await L.go(p, "ws-{ws}", 3500, "main h1"); }
  const card = p.locator("main section, main article, main .card, main div").filter({ hasText: /^Leaderboard for departments/ }).last();
  console.log((await p.locator("main").innerText()).slice(0, 2500));
  console.log(await p.evaluate(() => [...document.querySelectorAll("main input[type=file]")].map(i => (i.closest("label")?.innerText || "").slice(0, 60)).join(" | ")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
