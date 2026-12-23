// d07b and d07c from a new scope proposal (on a backup copy of the demo data)
const L = require("./lib.cjs");
(async () => {
  let p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/work", 3000);
  await p.locator("main tr", { hasText: "Sprint 3" }).first().locator("button", { hasText: "Change scope" }).click(); await p.waitForTimeout(2000);
  await p.locator("main label", { hasText: "DDMD-20 Refunds" }).locator("input").check();
  await p.locator("main label", { hasText: "DDMD-18 Audit log export" }).locator("input").check();
  const extra = p.locator("main fieldset").first().locator("label input:not(:checked)").first(); await extra.check();
  await p.locator("main textarea").first().fill("Refunds and the audit export can wait for Sprint 4; the pilot needs the new item first.");
  await p.locator("main button", { hasText: /^Propose$/ }).click(); await p.waitForTimeout(2500);
  p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  const t = p.locator("main").getByText(/Sprint 3 scope: \d+ added/).first(); const title = await t.innerText(); console.log("title:", title); await t.click(); await p.waitForTimeout(2000);
  const num = await p.evaluate(() => [...document.querySelectorAll("main *")].map((e) => e.textContent.trim()).find((x) => /^#\d+$/.test(x)));
  const id = (title.match(/#\d+/) || [num])[0] || "#"; console.log("id", id);
  await L.shoot(p, "d07b-decision", { clip: { from: ["main *", id], to: ["main button", "Reject"], pad: 16, padB: 20 },
    marks: [{ re: "^Take in: DDMD-", n: 1, pad: 3, to: { re: "^Impact:" } }, { sel: "main button", text: "Approve", n: 2, pad: 3 }, { sel: "main button", text: "Change before approving", n: 3, pad: 3, side: "above" }, { sel: "main button", text: "Reject", n: 4, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: "Change before approving" }).click(); await p.waitForTimeout(1500);
  await p.locator("main textarea").first().fill("Keep refunds in Sprint 3: the pilot bank tests them this sprint.");
  await p.locator("main fieldset label input:checked").first().uncheck();
  await L.shoot(p, "d07c-modify", { clip: { from: ["main *", id], to: ["main button", "Approve the changed version"], pad: 16, padB: 20 },
    marks: [{ sel: "main textarea", n: 1, pad: 3 }, { sel: "main fieldset", n: 2, pad: 3, wide: true }, { sel: "main button", text: "Approve the changed version", n: 3, pad: 3, side: "bottom" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
