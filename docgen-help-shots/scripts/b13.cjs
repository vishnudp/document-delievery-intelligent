const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/workflows", 3500);
  await p.evaluate(() => {
    const cards = [...document.querySelectorAll("main li")].filter(li => li.querySelector(":scope > strong") && li.querySelector(":scope > ol"));
    for (const c of cards) { const t = c.querySelector(":scope > strong").textContent.trim(); if (t === "Data health review") c.dataset.wf1 = 1; if (t === "Sprint planning") c.dataset.wf2 = 1; if (t === "Sprint review and closing") c.dataset.wf3 = 1; }
    const runs = [...document.querySelectorAll("main li, main div, main article")].filter(li => li.children.length > 1 && li.firstElementChild.tagName === "STRONG" && /started by/.test(li.textContent) && ![...li.children].some(c => /started by/.test(c.textContent) && c.children.length > 3));
    runs.forEach((r, i) => { const box = r.querySelector('ol') ? r : r.parentElement; box.dataset.run = i; }); console.log(runs.length);
  });
  await L.shoot(p, "d09-workflows", { clip: { from: ["main h2", "Workflows"], to: ["main [data-wf3]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-wf1]", n: 1, pad: 2, wide: true },
            { sel: "main [data-wf2] .di-inline", n: 2, pad: 3, wide: true, side: "bottom" },
            { sel: "main [data-wf3] ol li", re: "^Close the sprint", n: 3, pad: 2, wide: true, side: "right" }] });
  await L.shoot(p, "d09b-runs", { clip: { from: ["main h2", "Runs"], to: ["main [data-run='2']"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-run='2']", n: 1, pad: 2, wide: true },
            { sel: "main [data-run='0'] button", text: "Open the decision it waits for", n: 2, pad: 3, side: "above" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
