const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.evaluate(() => { for (const tr of document.querySelectorAll("main tr")) { const t = tr.textContent;
    if (/^Deployments \(GitHub/.test(t.trim())) tr.dataset.dep = 1; if (/^Jenkins deploys/.test(t.trim())) tr.dataset.jen = 1; if (/^HR system \(leave\)/.test(t.trim())) tr.dataset.hr = 1; } });
  await p.locator("main [data-dep] button", { hasText: "Test" }).click(); await p.waitForTimeout(2500);
  await L.shoot(p, "d19-connectors", { clip: { from: ["main h2", "Connectors"], to: ["main button", "Add a connector"], pad: 30, padB: 20 },
    marks: [{ sel: "main *", re: "^SonarQube: mock$", up: 1, n: 1, pad: 3, wide: true },
            { sel: "main [data-dep] td:nth-child(3)", n: 2, pad: 2, wide: true },
            { sel: "main .notice--ok", n: 3, pad: 2, wide: true },
            { sel: "main [data-dep] button", text: "Pull now", n: 4, pad: 3, side: "top" },
            { sel: "main button", text: "Add a connector", n: 5, pad: 3, side: "right" }] });
  await L.shoot(p, "d29-connectors-more", { clip: { from: ["main [data-hr]"], to: ["main [data-jen]"], pad: 20, padB: 20 },
    marks: [{ sel: "main [data-hr]", n: 1, pad: 1, wide: true }, { sel: "main [data-jen]", n: 2, pad: 1, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
