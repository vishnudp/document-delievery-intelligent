const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.evaluate(() => {
    const w = [...document.querySelectorAll("main *")].find(x => x.children.length && /^Where documents come from/.test(x.textContent.trim())); w.setAttribute("data-w", 1);
    const s = [...document.querySelectorAll("main select")]; s[s.length - 2].setAttribute("data-rf", 1);
    const f = [...document.querySelectorAll("main *")].filter(x => /^Leaderboard PRD\.txt/.test(x.textContent.trim()) && /Remove/.test(x.textContent) && !/Service levels/.test(x.textContent)).pop(); f.setAttribute("data-f", 1);
    const ex = [...document.querySelectorAll("main a, main button")].filter(x => x.textContent.trim() === "Exclude").pop(); ex.setAttribute("data-ex", 1);
    const up = [...document.querySelectorAll("main label")].filter(x => /^Upload files/.test(x.textContent.trim())).pop(); up.setAttribute("data-up", 1); });
  await L.shoot(p, "04f-files", { clip: { from: ["main [data-w]"], to: ["main [data-ex]"], pad: 20, padB: 24 },
    marks: [{ sel: "main [data-rf]", n: 1, pad: 3, side: "top" }, { sel: "main [data-f]", n: 2, pad: 3 }, { sel: "main [data-up]", n: 3, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
