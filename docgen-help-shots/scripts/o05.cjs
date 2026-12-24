const L = require("./lib.cjs");
(async () => {
  let p = await L.page("demo.admin", { width: 1440, height: 860 }, 1);
  await L.go(p, "projects", 3000, "main");
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/14-top.png", clip: { x: 0, y: 0, width: 1440, height: 152 } });
  await p.setViewportSize({ width: 1300, height: 860 });
  const shots = [["organisation/menu", "12d-menu", 900], ["organisation/roles", "13-roles", 860]];
  for (const [r, n, h] of shots) { await L.go(p, r, 3000, "main"); await p.evaluate(() => document.querySelectorAll("button").forEach(b => { if (/Ask the assistant/.test(b.textContent)) b.style.visibility = "hidden"; }));
    await p.screenshot({ path: `/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/${n}.png`, clip: { x: 0, y: 0, width: 1300, height: h } }); console.log("shot", n); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
