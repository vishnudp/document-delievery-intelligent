const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.evaluate(() => {
    const b = [...document.querySelectorAll("main button")].find(e => /is correct$/.test(e.textContent.trim())); b.parentElement.setAttribute("data-cf", 1);
    const r = document.querySelector("main table tbody tr"); r.setAttribute("data-r1", 1);
    const acc = [...r.querySelectorAll("button")].find(e => e.textContent.trim() === "Accept"); acc.parentElement.setAttribute("data-ar", 1); });
  await L.shoot(p, "06a-requirements", { clip: { from: ["body"], to: ["main [data-r1]"], pad: 0, padB: 30 },
    marks: [{ sel: "main [data-cf]", n: 1, pad: 4 }, { sel: "main [data-ar]", n: 2, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: /FR-003 is correct$/ }).click(); await p.waitForTimeout(3000);
  await p.evaluate(() => { const h = [...document.querySelectorAll("main *")].find(e => e.children.length === 0 && e.textContent.trim() === "Decision"); h.setAttribute("data-dec", 1); });
  await L.shoot(p, "06b-approve", { clip: { from: ["main [data-dec]"], to: ["main button", "Approve"], pad: 40, padB: 40 },
    marks: [{ sel: "main textarea", n: 1, pad: 3 }, { sel: "main button", text: "Approve", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
