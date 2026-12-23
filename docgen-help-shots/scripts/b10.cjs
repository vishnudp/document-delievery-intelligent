const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/work", 3000);
  await p.locator("main input[placeholder='Search title or key']").fill("DDMD-48"); await p.waitForTimeout(1500);
  await p.locator("main tr", { hasText: "DDMD-48" }).locator("button", { hasText: "Edit" }).first().click(); await p.waitForTimeout(2000);
  await p.locator("main button", { hasText: "Suggest from similar finished items" }).click(); await p.waitForTimeout(3000);
  await L.shoot(p, "d28-similar", { clip: { from: ["main .di-similar"], to: ["main .di-similar"], pad: 20, padB: 20 },
    marks: [{ sel: "main .di-similar .di-inline", n: 1, pad: 3, wide: true }, { sel: "main .di-similar p", re: "^About ", n: 2, pad: 3 }, { sel: "main .di-similar table", n: 3, pad: 3, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
