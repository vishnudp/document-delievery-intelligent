const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Document selection" }).first().click(); await p.waitForTimeout(3000);
  const a = p.locator("main label", { hasText: "A Overview summary" }).locator("input");
  if (await a.isChecked()) { await a.click(); await p.waitForTimeout(2500); }
  console.log("A checked:", await a.isChecked(), "|", (await p.locator("main").innerText()).match(/Event Hub \(MOCK-101\)[^\n]*/)[0]);
  await p.locator("main button", { hasText: /^Write it now$/ }).click(); await p.waitForTimeout(3000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("dialog[open], [role=dialog]")].map(d => d.innerText).join("\n")));
  const run = p.locator("dialog[open] button, [role=dialog] button", { hasText: /^Run step 13$|^Write|^Regenerate/ });
  if (await run.count()) await run.first().click(); await p.waitForTimeout(6000);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  console.log((await p.locator("main").innerText()).slice(0, 400));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
