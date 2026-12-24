const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.evaluate(() => { const r = [...document.querySelectorAll("main table tbody tr")].find(x => /SRS/.test(x.textContent)); r.setAttribute("data-srs", 1); });
  await L.shoot(p, "08a-review", { clip: { from: ["body"], to: ["main [data-srs]"], pad: 0, padB: 40 },
    marks: [{ sel: "main [data-srs] button, main [data-srs] a", text: "Preview", n: 1, pad: 3, side: "top" }, { sel: "main [data-srs] button", text: "Edit", n: 2, pad: 3, side: "top" }, { sel: "main [data-srs] button", text: "Approve", n: 3, pad: 3, side: "top" }] });
  await p.locator("main [data-srs] button", { hasText: /^Edit$/ }).click(); await p.waitForTimeout(3000);
  const d = p.locator("dialog[open], [role=dialog]").first();
  console.log((await d.innerText()).slice(0, 1200));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
