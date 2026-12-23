const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/settings", 3000);
  const info = await p.evaluate(() => {
    const h = [...document.querySelectorAll("main h3")].find(h => h.textContent === "Governance"); let t = h.nextElementSibling; while (t && !t.querySelector("table") && t.tagName !== "TABLE") t = t.nextElementSibling;
    t.setAttribute("data-gov", 1);
    const tr = [...t.querySelectorAll("tr")].find(r => /Default way of handling/.test(r.textContent)); tr.setAttribute("data-row", 1);
    return [...t.querySelectorAll("thead th")].map(x => x.textContent).join("|") + " :: " + [...tr.cells].map(c => c.textContent.slice(0, 40)).join(" | ");
  });
  console.log(info);
  await L.shoot(p, "d10-settings", { clip: { from: ["main h3", "Governance"], to: ["main [data-gov]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-row] td:first-child strong, main [data-row] td:first-child b, main [data-row] td:first-child div", n: 1, pad: 2 },
            { sel: "main [data-row] td:nth-child(3) > *", n: 2, pad: 2 }, { sel: "main [data-row] button", text: "Change", n: 3, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
