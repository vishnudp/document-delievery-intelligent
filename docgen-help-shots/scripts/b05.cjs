const L = require("./lib.cjs");
(async () => {
  let p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  await L.shoot(p, "d07a-register", { clip: { from: ["header"], to: ["main *", "#5"], pad: 0, padB: 40 },
    marks: [{ sel: "header a, header button, nav a, nav button", re: "^Decisions\\s*\\d+$", n: 1, pad: 3, side: "bottom" }, { sel: "main button", text: "Open", n: 2, pad: 3, to: { sel: "main button", text: "All" } },
      { sel: "main *", re: "^#18\\s*Scope of Sprint 3", n: 3, pad: 3, wide: true }] });
  await p.locator("main").getByText("Scope of Sprint 3: +2 / −1", { exact: false }).first().click(); await p.waitForTimeout(1500);
  // dm opens calibration for d17 later; now pm for the decision itself
  p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  await p.locator("main").getByText("Scope of Sprint 3: +2 / −1", { exact: false }).first().click(); await p.waitForTimeout(2000);
  await L.shoot(p, "d07b-decision", { clip: { from: ["main *", "#18"], to: ["main button", "Reject"], pad: 16, padB: 20 },
    marks: [{ re: "^Take in: DDMD-23", n: 1, pad: 3, to: { re: "^Impact:" } }, { sel: "main button", text: "Approve", n: 2, pad: 3 }, { sel: "main button", text: "Change before approving", n: 3, pad: 3, side: "above" }, { sel: "main button", text: "Reject", n: 4, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: "Change before approving" }).click(); await p.waitForTimeout(1500);
  await p.locator("main textarea").first().fill("Keep the upload limits in Sprint 3: the security review needs them.");
  await p.locator("main label", { hasText: "DDMD-19" }).locator("input").uncheck();
  await L.shoot(p, "d07c-modify", { clip: { from: ["main *", "#18"], to: ["main button", "Approve the changed version"], pad: 16, padB: 20 },
    marks: [{ sel: "main textarea", n: 1, pad: 3 }, { sel: "main fieldset", n: 2, pad: 3, wide: true }, { sel: "main button", text: "Approve the changed version", n: 3, pad: 3, side: "bottom" }] });
  await p.locator("main button", { hasText: "Approve the changed version" }).click(); await p.waitForTimeout(2500);
  await p.locator("main button", { hasText: /^Carried out$/ }).click(); await p.waitForTimeout(2000);
  await p.locator("main").getByText("Scope of Sprint 3: +2 / −1", { exact: false }).first().click(); await p.waitForTimeout(2000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_a.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
