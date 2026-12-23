const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/agile", 3000);
  await p.locator("main h3", { hasText: "Try next sprint" }).waitFor({ timeout: 60000 });
  await p.evaluate(() => {
    const h = [...document.querySelectorAll("main h3")].find(h => h.textContent.startsWith("Try next sprint")); let n = h.nextElementSibling; while (n && !n.querySelector("table") && n.tagName !== "TABLE") n = n.nextElementSibling; n.setAttribute("data-try", 1);
    const t = [...document.querySelectorAll("main div")].filter(e => /^\s*Done/.test(e.textContent) && /Escaped defects/.test(e.textContent)).sort((a, b) => a.textContent.length - b.textContent.length)[0]; t.setAttribute("data-tiles", 1);
    const s = [...document.querySelectorAll("main select")].find(s => [...s.options].some(o => /Sprint 1/.test(o.text))); s.setAttribute("data-per", 1); });
  await L.shoot(p, "ag-retro", { clip: { from: ["main h2", "Automated retrospective"], to: ["main [data-try]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-per]", n: 1, pad: 3 }, { sel: "main [data-tiles]", n: 2, pad: 3, wide: true },
            { sel: "main h3", text: "What went well", n: 3, pad: 3 }, { sel: "main h3", text: "What slowed us down", n: 4, pad: 3 }, { sel: "main h3", text: "Try next sprint", n: 5, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
