// 11a: Settings > Portals filled in, three marks; then saved
const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/settings/portals", 3000, "main h1");
  const ins = p.locator("main input:not([type=checkbox]):not([type=radio])");
  await ins.nth(0).fill("Web portal"); await ins.nth(1).fill("http://localhost:8079/"); await ins.nth(2).fill("Learner");
  console.log(await p.evaluate(() => [...document.querySelectorAll("main input")].map((e) => e.getAttribute("aria-label")).join(" | ")));
  await p.waitForTimeout(600);
  await p.evaluate(() => { const n = document.querySelectorAll("main input")[0]; let r = n.parentElement; while (r && !r.contains(document.querySelectorAll("main input")[1])) r = r.parentElement; r.setAttribute("data-p1", 1);
    const ro = document.querySelectorAll("main input")[2]; let q = ro.parentElement; while (q && ![...q.querySelectorAll("button")].some((b) => /^Sign in/.test(b.textContent.trim()))) q = q.parentElement; q.setAttribute("data-p2", 1); });
  await L.shoot(p, "11a-portal", { clip: { from: ["main h1", "Project settings"], to: ["main button", "Save settings"], pad: 24, padB: 40 }, after: async (p) => p.mouse.move(1470, 940),
    marks: [{ sel: "[data-p1]", n: 1, pad: 3 }, { sel: "[data-p2]", n: 2, pad: 3 }, { sel: "main button", text: "Save settings", n: 3, pad: 3 }] });
  await p.locator("main button", { hasText: /^Save settings$/ }).click(); await p.waitForTimeout(2000);
  console.log(await p.evaluate(() => document.querySelector("main").innerText.slice(-600)));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
