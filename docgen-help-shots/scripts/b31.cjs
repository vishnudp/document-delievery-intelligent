const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/meetings", 3000);
  await p.locator("main tr", { hasText: "Sprint 3 review" }).locator("button", { hasText: /^View$/ }).click(); await p.waitForTimeout(2000);
  await p.evaluate(() => { const h = [...document.querySelectorAll("main h4")].find(h => /Suggested by the local model/.test(h.textContent)); h.setAttribute("data-sh", 1); h.nextElementSibling.setAttribute("data-sp", 1); h.nextElementSibling.nextElementSibling.querySelector("li").setAttribute("data-s1", 1);
    const a = [...document.querySelectorAll("main button")].find(b => /Ask the local model again/.test(b.textContent)); a.setAttribute("data-again", 1); });
  await L.shoot(p, "d25-meeting-model", { clip: { from: ["main [data-sh]"], to: ["main [data-again]"], pad: 30, padB: 24 },
    marks: [{ sel: "main [data-sp]", n: 1, pad: 3, wide: true }, { sel: "main [data-s1]", n: 2, pad: 3, wide: true },
            { sel: "main button", re: "^Propose 2 suggestion", n: 3, pad: 3, side: "right" }, { sel: "main [data-again]", n: 4, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
