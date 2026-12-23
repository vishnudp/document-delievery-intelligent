const L = require("./lib.cjs");
(async () => {
  let p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  await p.locator("main button", { hasText: /^Carried out$/ }).click(); await p.waitForTimeout(2000);
  await p.locator("main *", { hasText: /^#18/ }).last().click(); await p.waitForTimeout(2000);
  await p.locator("main input[placeholder='Note']").first().fill("Both items finished in the sprint; no spill-over.");
  await L.shoot(p, "d08-outcome", { clip: { from: ["main *", "#18"], to: ["main button", "Record"], pad: 16, padB: 24 },
    marks: [{ re: "^Result: ", n: 1, pad: 3 }, { re: "^How did it turn out\\?", n: 2, pad: 3, to: { sel: "main input[placeholder='Note']" } }, { sel: "main button", text: "Record", n: 3, pad: 3, side: "right" }] });
  p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  await p.locator("main").getByText("Calibrate the T-shirt sizes", { exact: false }).first().click(); await p.waitForTimeout(2000);
  await p.locator("main summary", { hasText: "Evidence" }).first().click(); await p.waitForTimeout(800);
  await L.shoot(p, "d17-calibrate", { clip: { from: ["main *", "#14"], to: ["main button", "Reject"], pad: 16, padB: 24 },
    marks: [{ re: "^#14\\s*Calibrate", n: 1, pad: 3, to: { re: "^DDMD-9 Reset a forgotten password" } , wide: true }, { sel: "main button", text: "Approve", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
