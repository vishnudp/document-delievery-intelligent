const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main button", { hasText: /^All$/ }).click().catch(()=>{}); await p.waitForTimeout(1500);
  await p.evaluate(() => { const l = [...document.querySelectorAll("main label")].find(e => /Overview summary/.test(e.textContent)); let g = l; while (g && !/User manual/.test(g.textContent)) g = g.parentElement; g.setAttribute("data-grid", 1); });
  await L.shoot(p, "03-documents", { clip: { from: ["main"], to: ["main button", "Confirm documents"], pad: 0, padB: 30 },
    marks: [{ sel: "main [data-mode]", n: 1, pad: 3, side: "top" }, { sel: "main [data-grid]", n: 2, pad: 4 }, { sel: "main button", text: "Confirm documents", n: 3, pad: 3 }] });
  await p.locator("main button", { hasText: /^Choose$/ }).click(); await p.waitForTimeout(800);
  for (const d of ["I User manual", "H SDD", "G LLD", "F HLD", "E Context diagrams", "D API documentation"]) {
    await p.locator("main label", { hasText: d }).locator("input").click(); await p.waitForTimeout(1500); }
  await p.locator("main button", { hasText: "Confirm documents" }).click(); await p.waitForTimeout(8000);
  for (let i = 0; i < 60; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(5000); }
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log((await p.locator("main").innerText()).slice(0, 3000));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
