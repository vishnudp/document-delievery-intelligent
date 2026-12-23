const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/reports", 3000);
  await p.evaluate(() => {
    const tabs = [...document.querySelectorAll("main table")];
    const r = tabs.find(t => /Report/.test(t.querySelector("thead")?.textContent || "")); r.setAttribute("data-rep", 1);
    for (const tr of r.querySelectorAll("tbody tr")) { if (/Sprint 3/.test(tr.textContent)) tr.lastElementChild.setAttribute("data-a3", 1); if (/project report/.test(tr.textContent)) tr.setAttribute("data-pr", 1); }
    const f = document.querySelector("main select[aria-label='Kind']").parentElement; f.setAttribute("data-wf", 1);
    const tr = tabs.find(t => /Say\/do/.test(t.querySelector("thead")?.textContent || "")); let n = tr.closest("div").nextElementSibling; (n && n.tagName === "UL" ? n : tr).setAttribute("data-trend", 1);
    const v = tabs.find(t => /How/.test(t.querySelector("thead")?.textContent || "") && /Version/.test(t.querySelector("thead")?.textContent || "")); v.setAttribute("data-ver", 1);
  });
  await L.shoot(p, "d25-report", { clip: { from: ["main h2", "Reports"], to: ["main [data-rep]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-wf]", n: 1, pad: 3, wide: true }, { sel: "main [data-a3]", n: 2, pad: 2, wide: true }] });
  await L.shoot(p, "d20-report-published", { clip: { from: ["main h2", "Reports"], to: ["main [data-rep]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-pr] td:nth-child(3)", n: 1, pad: 2, wide: true, side: "right" }, { sel: "main [data-pr] button", re: "^Publish again", n: 2, pad: 3, side: "right" }] });
  await L.shoot(p, "d26-trends", { clip: { from: ["main h2", "Trends across quarters"], to: ["main [data-trend]"], pad: 30, padB: 20 } });
  await p.locator("main button", { hasText: "Compare with now" }).click(); await p.waitForTimeout(2000);
  await p.evaluate(() => { const h = [...document.querySelectorAll("main h2")].find(h => h.textContent === "Versions of the sizing table"); h.setAttribute("data-vh", 1); const bh = [...document.querySelectorAll("main h2")].find(h => h.textContent === "Baselines"); bh.parentElement.setAttribute("data-bend", 1); });
  await L.shoot(p, "d27-baselines", { clip: { from: ["main h2", "Baselines"], to: ["main [data-bend]"], pad: 30, padB: 20 },
    marks: [{ sel: "main button", text: "Propose freezing the baseline", n: 1, pad: 3, side: "right" }, { sel: "main button", re: "^(Compare with now|Close)", n: 2, pad: 3, side: "right" }] });
  await L.shoot(p, "d28b-sizing", { clip: { from: ["main [data-vh]"], to: ["main [data-ver]"], pad: 30, padB: 20 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
