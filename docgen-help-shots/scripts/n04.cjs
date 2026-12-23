const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 900 }, 1.5);
  const only = process.argv.slice(2);
  const want = (n) => !only.length || only.includes(n);
  if (want("rq-home")) { await L.go(p, "requirements", 3000, "main");
    await L.shoot(p, "rq-home", { clip: { from: ["body"], to: ["main"], pad: 0, padB: 0, max: 780 },
      marks: [{ sel: "header button, header a, nav button, nav a", re: "^Requirement Intelligence$", n: 1, pad: 3, side: "bottom" }, { sel: "main button, main a", re: "New requirement run$", n: 2, pad: 3 }, { sel: "main button, main a", text: "Meetings", n: 3, pad: 3, side: "right" }] }); }
  if (want("rq-meetings")) { await L.go(p, "ws-{ws}/requirements/meetings", 3000, "main");
    await p.evaluate(() => { const h = [...document.querySelectorAll("main *")].find(e => e.children.length === 0 && e.textContent.trim() === "Discovery workshop: event reminders"); let c = h; while (c && !/Open questions \(/.test(c.textContent)) c = c.parentElement; c.setAttribute("data-mt", 1);
      const q = [...c.querySelectorAll("*")].filter(e => /^Open questions \(/.test(e.textContent.trim())); q[0].setAttribute("data-oq", 1);
      const r = [...c.querySelectorAll("*")].filter(e => /line 2$/.test(e.textContent.trim())).pop(); r.setAttribute("data-l2", 1); });
    await L.shoot(p, "rq-meetings", { clip: { from: ["main"], to: ["main [data-mt]"], pad: 0, padB: 20 },
      marks: [{ sel: "main button", text: "Record a meeting", n: 1, pad: 3, side: "left" }, { sel: "main [data-l2]", up: 1, n: 2, pad: 3, wide: true }, { sel: "main [data-oq]", n: 3, pad: 3, wide: true }] }); }
  if (want("ag-requirements")) { await L.go(p, "ws-{ws}/delivery/requirements", 3500, "main");
    await L.shoot(p, "ag-requirements", { clip: { from: ["main"], to: ["main"], pad: 0, max: 900 },
      marks: [{ sel: "main button, main a", re: "Open Requirement Intelligence$", n: 1, pad: 3 }, { re: "^From meetings:", sel: "main p, main div", n: 2, pad: 3 }] }); }
  if (want("ag-engineering")) { await L.go(p, "ws-{ws}/delivery/engineering", 6000, "main");
    await p.locator("main button, main a", { hasText: /^Code intelligence$/ }).first().click(); await p.waitForTimeout(5000);
    await p.evaluate(() => { const w = [...document.querySelectorAll("main *")].filter(e => /^Warning/.test(e.textContent.trim()) && /DDMD-30 is done/.test(e.textContent)).pop(); w.setAttribute("data-w", 1); });
    await L.shoot(p, "ag-engineering", { clip: { from: ["main"], to: ["main"], pad: 0, max: 1000 }, marks: [{ sel: "main button, main a", text: "Code intelligence", n: 1, pad: 3, side: "top" }, { sel: "main [data-w]", n: 2, pad: 3, wide: true }] }); }
  if (want("ag-devops")) { await L.go(p, "ws-{ws}/delivery/devops", 5000, "main");
    await p.locator("main select").first().selectOption({ index: 1 }); await p.waitForTimeout(5000);
    await L.shoot(p, "ag-devops", { clip: { from: ["main"], to: ["main button", "Check and propose the release"], pad: 0, padB: 24 }, marks: [{ sel: "main select", n: 1, pad: 3 }, { sel: "main *", re: "^NOT READY$", n: 2, pad: 3 }, { sel: "main button", text: "Check and propose the release", n: 3, pad: 3 }] }); }
  if (want("ag-production")) { await L.go(p, "ws-{ws}/delivery/operations", 6000, "main");
    await p.locator("main button, main a", { hasText: /^Incident intelligence$/ }).first().click(); await p.waitForTimeout(5000);
    await p.evaluate(() => { const w = [...document.querySelectorAll("main *")].filter(e => /^Warning/.test(e.textContent.trim()) && /began 40 min after/.test(e.textContent)).pop(); w.setAttribute("data-w", 1); });
    await L.shoot(p, "ag-production", { clip: { from: ["main"], to: ["main [data-w]"], pad: 0, padB: 20 }, marks: [{ sel: "main button, main a", text: "Incident intelligence", n: 1, pad: 3, side: "top" }, { sel: "main [data-w]", n: 2, pad: 3, wide: true }] }); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
