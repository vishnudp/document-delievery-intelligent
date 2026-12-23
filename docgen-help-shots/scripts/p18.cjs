const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  console.log((await p.locator("main").innerText()).slice(0, 300));
  const b = p.locator("main button", { hasText: /^Write it now$|generate documents$/i });
  await b.first().click(); await p.waitForTimeout(3000);
  const run = p.locator("dialog[open] button, [role=dialog] button", { hasText: /^Run step 13$|^Write$/ });
  if (await run.count()) await run.first().click(); await p.waitForTimeout(6000);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  console.log((await p.locator("main").innerText()).slice(0, 300));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
