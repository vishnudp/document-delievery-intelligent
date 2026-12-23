const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main select").first().selectOption({ label: "local-fast (qwen3:4b)" }); await p.waitForTimeout(800);
  await p.locator("main button", { hasText: /generate documents$/i }).click(); await p.waitForTimeout(5000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("dialog[open], [role=dialog]")].map(d => d.innerText).join("\n----\n"))); await p.locator("dialog[open] button, [role=dialog] button", { hasText: /^Run step 13$/ }).click(); await p.waitForTimeout(6000); console.log((await p.locator("main").innerText()).slice(0, 500));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
