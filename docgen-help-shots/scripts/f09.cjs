const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Extract and normalize" }).first().click(); await p.waitForTimeout(3000);
  await p.getByText(/^Leaderboard for departments/).first().click(); await p.waitForTimeout(1500);
  await p.locator("main button, main a", { hasText: /^Service levels \(scan\)\.pdf$/ }).first().click(); await p.waitForTimeout(5000);
  await p.locator("main a, main button", { hasText: /^Compare with the page$/ }).first().click(); await p.waitForTimeout(4000);
  await p.evaluate(() => { const c = [...document.querySelectorAll("main *")].filter(x => /^Service levels \(scan\)\.pdf\s*Close/.test(x.textContent.trim())).pop(); c.setAttribute("data-pan", 1); });
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" }); console.log(await p.evaluate(() => { const e = document.querySelector("main [data-pan]"); const r = e.getBoundingClientRect(); return e.tagName + " " + e.className + " " + JSON.stringify(r) + " pos=" + getComputedStyle(e).position; }));
  await p.evaluate(() => document.querySelectorAll("button").forEach(b => { if (/Ask the assistant/.test(b.textContent)) b.style.visibility = "hidden"; }));
  await L.shoot(p, "04e-scan", { element: "aside.peek", marks: [{ sel: "aside.peek a, aside.peek button", text: "Hide the page", n: 1, pad: 3, side: "bottom" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
