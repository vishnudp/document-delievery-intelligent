const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/overview", 4000);
  await p.locator("main button", { hasText: /^Forecast$/ }).click(); await p.waitForTimeout(3000);
  await p.locator("main label", { hasText: "Capacity change" }).locator("input").fill("20"); await p.locator("main button", { hasText: /^Compare$/ }).click(); await p.waitForTimeout(3000);
  console.log(await p.evaluate(() => { const h = [...document.querySelectorAll("main h3")].find(e => e.textContent.startsWith("What if")); return h.parentElement.outerHTML.slice(1900, 4000); }));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
