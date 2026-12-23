const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/reports", 3000);
  await p.evaluate(() => { const r = [...document.querySelectorAll("main tr")].find(tr => /Sprint 3/.test(tr.textContent)); r.setAttribute("data-r3", 1); });
  await p.locator("main [data-r3] button", { hasText: /^View$/ }).click(); await p.waitForTimeout(2000);
  await p.evaluate(() => { const r = document.querySelector("main [data-r3]"); const t = r.closest("table"); t.setAttribute("data-rt", 1); t.parentElement.nextElementSibling.setAttribute("data-pre", 1); });
  await L.shoot(p, "d26-report-summary", { clip: { from: ["main [data-rt]"], to: ["main [data-pre]"], pad: 20, padB: 20 },
    marks: [{ sel: "main [data-r3] *", re: "^summary by model$", n: 1, pad: 3, side: "right" }, { sel: "main [data-r3] button", re: "Summary in words again", n: 2, pad: 3, side: "above" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
