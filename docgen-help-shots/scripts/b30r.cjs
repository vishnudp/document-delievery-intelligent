const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/reports", 3000);
  await p.evaluate(() => { const r = [...document.querySelectorAll("main tr")].find(tr => /Sprint 3/.test(tr.textContent)); r.setAttribute("data-r3", 1); });
  const b = p.locator("main [data-r3] button", { hasText: /Summary in words again|Summary in words/ }).first();
  console.log("button:", await b.innerText());
  await b.click();
  for (let i = 0; i < 60; i++) { await p.waitForTimeout(5000); const t = await p.evaluate(() => document.querySelector("main").innerText); if (/Nothing was changed|could not|failed/i.test(t)) { console.log("PROBLEM", t.match(/[^\n]*(Nothing was changed|could not|failed)[^\n]*/i)[0]); break; } if (!(await p.locator("main [data-r3] button[disabled], main [data-r3] .spinner").count())) { console.log("done after", (i + 1) * 5, "s"); break; } }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
