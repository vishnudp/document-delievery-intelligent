const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/meetings", 3000);
  await p.locator("main tr", { hasText: "Sprint 3 planning" }).locator("button", { hasText: /^View$/ }).click(); await p.waitForTimeout(2000);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main summary")].find(s => s.textContent.trim() === "Notes"); s && s.setAttribute("data-notes", 1); });
  await L.shoot(p, "d24-meeting", { clip: { from: ["main h2", "Meetings"], to: ["main [data-notes]"], pad: 30, padB: 20 },
    marks: [{ sel: "main tr", text: "Sprint 3 planning", n: 1, pad: 1, wide: true }, { sel: "main button", text: "Propose 2 as work items", n: 2, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
