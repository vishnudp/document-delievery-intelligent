const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/docs", 5000, "body");
  await p.locator("a, button", { hasText: /^Choose versions/ }).first().click(); await p.waitForTimeout(3000);
  const labels = await p.locator("main label:has(input[type=checkbox])").allInnerTexts(); console.log("CB:", labels.map(l => l.replace(/\n/g, " ").slice(0, 40)).join(" | "));
  for (const t of ["Key links", "SRS"]) { const l = p.locator("main label:has(input[type=checkbox])", { hasText: t }).first(); if (await l.count()) { const i = l.locator("input"); if (!(await i.isChecked())) await i.check(); } }
  await p.waitForTimeout(1500);
  const b = p.locator("main button", { hasText: /^Put \d+ pages? on the public site/ }); console.log("btn", await b.innerText());
  await b.click(); await p.waitForTimeout(8000);
  console.log((await p.locator("main").innerText()).match(/The public docs site[\s\S]{0,900}/)[0]);
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
