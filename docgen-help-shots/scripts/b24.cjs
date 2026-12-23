const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/finance", 3000);
  await p.evaluate(() => { const f = [...document.querySelectorAll("main form")].find(f => f.querySelector("input[aria-label='Cost rate']")); f.setAttribute("data-rf", 1);
    const h = [...document.querySelectorAll("main h2")].find(h => h.textContent === "Cost and budget"); h.nextElementSibling.setAttribute("data-head", 1); });
  await L.shoot(p, "d29-finance", { clip: { from: ["main h2", "Cost and budget"], to: ["main [data-rf]"], pad: 30, padB: 20 },
    marks: [{ sel: "main h3", text: "Cost per person", n: 1, pad: 3 }, { sel: "main [data-head]", n: 2, pad: 3, side: "right" }, { sel: "main h3", text: "Rates", n: 4, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
