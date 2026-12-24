const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  const sels = p.locator("main select"); const files = p.locator("main input[type=file]");
  const n = await files.count(); const fi = files.nth(n - 1);
  // the type select of the last feature is the last select
  const typeSel = sels.nth((await sels.count()) - 1);
  await typeSel.selectOption({ label: "PRD" }); await fi.setInputFiles("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/files/Leaderboard PRD.txt"); await p.waitForTimeout(4000);
  await typeSel.selectOption({ label: "Other" }).catch(() => {}); const fi2 = p.locator("main input[type=file]").last();
  await fi2.setInputFiles("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/files/Service levels (scan).pdf"); await p.waitForTimeout(5000);
  const t = await p.locator("main").innerText(); console.log(t.slice(t.indexOf("Leaderboard for departments\n"), t.indexOf("Confirm features")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
