const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Generation engine" }).first().click(); await p.waitForTimeout(3000);
  console.log((await p.locator("main").innerText()).slice(0, 700));
  console.log(await p.evaluate(() => [...document.querySelectorAll("main button, main select")].map(e => e.tagName + ":" + e.textContent.trim().slice(0, 40)).join(" | ")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
