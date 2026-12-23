const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Bulk import" }).first().click(); await p.waitForTimeout(3000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main tr")].filter(x => /Leaderboard/.test(x.textContent)).map(r => r.innerHTML.slice(0, 800)).join("\n")));
  const row = p.locator("main table tbody tr", { hasText: "Leaderboard for departments" });
  await row.locator("select").selectOption({ label: "Uploaded files only" }); await p.waitForTimeout(2500);
  await p.evaluate(() => { const e = [...document.querySelectorAll("main *")].find(x => x.children.length && /^Where documents come from/.test(x.textContent.trim())); e.setAttribute("data-w", 1);
    const r = [...document.querySelectorAll("main table tbody tr")].find(x => /Leaderboard/.test(x.textContent)); r.querySelector("select").setAttribute("data-s", 1); });
  await L.shoot(p, "02c-files-or-jira", { clip: { from: ["main [data-w]"], to: ["main table"], pad: 20, padB: 20 },
    marks: [{ sel: "main a, main button", re: "^Use uploaded files for all$", n: 1, pad: 3 }, { sel: "main [data-s]", n: 2, pad: 3 }] });
  console.log((await p.locator("main").innerText()).match(/Where documents come from[^\n]*/)[0]);
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
