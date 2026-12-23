const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("button", { hasText: /^6\s*Source discovery/ }).first().click().catch(async () => { await p.locator("button", { hasText: /Source discovery/ }).first().click(); }); await p.waitForTimeout(2500);
  await p.locator("main button, main a", { hasText: /^Collapse all$/ }).first().click().catch(() => {}); await p.waitForTimeout(800);
  await p.locator("main summary", { hasText: /^Leaderboard for departments/ }).first().click(); await p.waitForTimeout(1500);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main summary")].find(x => /^Leaderboard for departments/.test(x.textContent.trim())); const det = s.closest("details"); det.setAttribute("data-lb", 1);
    const t = [...det.querySelectorAll("table")].pop(); if (t) t.setAttribute("data-t", 1);
    const need = [...det.querySelectorAll("*")].find(x => x.children.length === 0 && x.textContent.trim() === "What this feature needs"); if (need) need.parentElement.setAttribute("data-need", 1);
    const rf = [...det.querySelectorAll("select")][0]; if (rf) rf.setAttribute("data-rf", 1); });
  console.log((await p.locator("main [data-lb]").innerText()).slice(0, 1500));
  await L.shoot(p, "04g-files-step6", { clip: { from: ["main [data-lb]"], to: ["main [data-lb]"], pad: 16, padB: 16, max: 1100 },
    marks: [{ sel: "main [data-lb] li, main [data-lb] div, main [data-lb] p", re: "Code repositories: No repository", n: 1, pad: 3, wide: true }, { sel: "main [data-rf]", n: 2, pad: 3, side: "top" }, { sel: "main [data-t]", n: 3, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
