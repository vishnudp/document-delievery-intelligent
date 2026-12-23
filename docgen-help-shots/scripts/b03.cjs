const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/work", 3000);
  await p.locator("main input[placeholder='Search title or key']").fill("DDMD-16"); await p.waitForTimeout(1500);
  await p.locator("main a, main button", { hasText: /^DDMD-16$/ }).first().click(); await p.waitForTimeout(2500);
  const row = p.locator("main button", { hasText: "Record" }).locator("xpath=..");
  await row.locator("input[placeholder='Hours']").fill("3"); await row.locator("input[placeholder='Note']").fill("Signed callback from the bank");
  await p.locator("main button", { hasText: "Record" }).click(); await p.waitForTimeout(2500);
  await L.shoot(p, "d05-effort", { clip: { from: ["main h3, main h4, main strong", "Effort"], to: ["main input[placeholder='Key of the other item']"], pad: 24, padB: 24 },
    marks: [{ sel: "main button", text: "Record", up: 1, wide: true, n: 1, pad: 3 }, { sel: "main input[placeholder='Key of the other item']", up: 1, wide: true, n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
