const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/team", 3000);
  await p.locator("main select[aria-label='Sprint']").selectOption({ label: "Sprint 3 (active)" }).catch(async () => { const o = await p.locator("main select[aria-label='Sprint'] option").allTextContents(); console.log(o); });
  await p.waitForTimeout(2000);
  console.log(await p.evaluate(() => { const h = [...document.querySelectorAll("main h2")].find(h => h.textContent.startsWith("Capacity of a sprint")); return h.parentElement.outerHTML.replace(/ class="[^"]*"/g, "").slice(0, 3500); }));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
