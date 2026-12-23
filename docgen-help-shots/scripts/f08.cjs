const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Extract and normalize" }).first().click(); await p.waitForTimeout(3000);
  await p.getByText(/^Leaderboard for departments/).first().click(); await p.waitForTimeout(1500);
  const t = await p.locator("main").innerText(); console.log(t.slice(t.indexOf("Leaderboard for departments 2"), t.indexOf("Leaderboard for departments 2") + 1200));
  console.log(await p.evaluate(() => [...document.querySelectorAll("main button, main a")].map(b => b.textContent.trim()).filter(Boolean).join(" | ")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
