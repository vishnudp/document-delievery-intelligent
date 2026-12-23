const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  if (/Gate A/.test(await p.locator("main h1").first().innerText())) { await p.locator("main button", { hasText: /^Approve$/ }).click(); await p.waitForTimeout(5000); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
