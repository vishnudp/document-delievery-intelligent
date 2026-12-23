const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/team", 3000);
  await p.locator("main select[aria-label='Sprint']").selectOption({ label: "Sprint 3 (active)" }); await p.waitForTimeout(2000);
  const tag = () => p.evaluate(() => {
    const tabs = [...document.querySelectorAll("main table")];
    const cap = tabs.find(t => /Days off/.test(t.querySelector("thead")?.textContent || "")); cap && cap.setAttribute("data-cap", 1);
    const lv = tabs.find(t => /From where/.test(t.querySelector("thead")?.textContent || "")); lv && lv.setAttribute("data-lv", 1);
    const hol = tabs.find(t => /Calendar/.test(t.querySelector("thead")?.textContent || "")); hol && hol.setAttribute("data-hol", 1);
    const team = tabs.find(t => /Hours per day/.test(t.querySelector("thead")?.textContent || "")); team && team.querySelector("tbody tr td:last-child").setAttribute("data-act", 1);
    for (const tr of cap ? cap.querySelectorAll("tbody tr") : []) if (/^demo\.pm/.test(tr.textContent.trim())) tr.setAttribute("data-pm", 1);
    const f = [...document.querySelectorAll("main form")].find(f => /Add leave/.test(f.textContent)); f && f.setAttribute("data-lf", 1);
    const hf = [...document.querySelectorAll("main form")].find(f => /Add holiday/.test(f.textContent)); hf && hf.setAttribute("data-hf", 1);
  });
  await tag();
  const off = p.locator("main [data-pm] input").first();
  await off.fill("1"); await off.press("Tab"); await p.waitForTimeout(2000); await tag();
  await L.shoot(p, "d20-team", { clip: { from: ["main h2", "Team"], to: ["main [data-cap]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-act]", n: 1, pad: 3, side: "right" }, { sel: "main select[aria-label='Sprint']", n: 2, pad: 3 },
            { sel: "main [data-pm] input", n: 3, pad: 3 }, { sel: "main button", text: "Use ", n: 3, pad: 3, side: "right" },
            { sel: "main [data-cap] th", text: "Load", n: 4, pad: 3, side: "right" }] });
  await L.shoot(p, "d27-leave", { clip: { from: ["main [data-cap]"], to: ["main [data-lf]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-cap] th", text: "Leave", n: 1, pad: 3, side: "top" }, { sel: "main h2", text: "Leave", n: 2, pad: 3 },
            { sel: "main [data-lv] td", text: "HR system", n: 3, pad: 3, side: "right" }, { sel: "main [data-lf]", n: 4, pad: 3, wide: true }] });
  await L.shoot(p, "d21-holidays", { clip: { from: ["main h2", "Holiday calendar"], to: ["main [data-hf]"], pad: 30, padB: 50 },
    marks: [{ sel: "main h2", text: "Holiday calendar", n: 1, pad: 3 }, { sel: "main [data-hol]", n: 2, pad: 2, wide: true },
            { sel: "main button", text: "Add holiday", n: 3, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
