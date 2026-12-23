const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main button, main a", { hasText: /^Expand all$/ }).first().click().catch(() => {}); await p.waitForTimeout(1000);
  for (let k = 0; k < 6; k++) { const inp = p.locator("main input[placeholder='Why it is fine to continue without it']"); if (!(await inp.count())) break;
    await inp.first().fill("Help pictures: no code in this test project."); await p.locator("main a, main button", { hasText: /^Continue without it$/ }).first().click(); await p.waitForTimeout(2500); }
  await p.locator("main button", { hasText: /^Confirm sources$/ }).click(); await p.waitForTimeout(6000);
  for (let i = 0; i < 40; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(3000); }
  await L.go(p, "ws-{ws}", 3500, "main h1");
  console.log((await p.locator("main").innerText()).slice(0, 800));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
