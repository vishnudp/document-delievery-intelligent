const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/work", 3000);
  const s3 = p.locator("main tr", { hasText: "Sprint 3" }).first();
  await L.shoot(p, "d03a-periods", { clip: { from: ["main h2", "Quarters, sprints, releases and phases"], to: ["main h2", "Work items"], pad: 20, toTop: true, padB: 16 },
    marks: [{ sel: "main input[placeholder^='Name, e.g.']", up: 1, wide: true, n: 1, pad: 3 }, { sel: "main tr:nth-child(10) button", text: "Start", n: 2, pad: 3 },
      { sel: "main tr:nth-child(8) button", text: "Change scope", n: 3, pad: 3, side: "above" }, { sel: "main tr:nth-child(8) button", text: "Propose closing", n: 4, pad: 3, side: "above" }] });
  await L.shoot(p, "d04-items", { clip: { from: ["main h2", "Work items"], to: ["main td", "DDMD-8"], pad: 20, padB: 14 },
    marks: [{ sel: "main input[placeholder='Search title or key']", n: 1, pad: 3, side: "right" }, { sel: "main select", text: "No epic", n: 2, pad: 3, side: "top" },
      { sel: "main button", text: "Add", nth: 1, n: 3, pad: 3, side: "right" }, { sel: "main th", text: "Parent", n: 4, pad: 3, side: "right" }] });
  await s3.locator("button", { hasText: "Change scope" }).click(); await p.waitForTimeout(2000);
  await p.locator("main label", { hasText: "DDMD-20 Refunds" }).locator("input").check();
  await p.locator("main label", { hasText: "DDMD-18 Audit log export" }).locator("input").check();
  const why = p.locator("main textarea").first();
  await why.fill("Refunds and the audit export can wait for Sprint 4, so Sprint 3 is not overloaded.");
  await L.shoot(p, "d03b-scope", { clip: { from: ["main *", "Change the scope of Sprint 3"], to: ["main button", "Propose"], pad: 20, padB: 10 },
    marks: [{ sel: "main fieldset", n: 1, pad: 3, wide: true, to: { sel: "main fieldset", nth: 1 } }, { sel: "main button", text: "Propose", n: 2, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
