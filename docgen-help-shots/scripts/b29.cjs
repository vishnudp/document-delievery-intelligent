const L = require("./lib.cjs");
(async () => {
  const p = await L.page("boss", { width: 1300, height: 900 }, 1);
  await L.go(p, "platform/delivery", 4000, "main h2");
  await p.evaluate(() => { const t = [...document.querySelectorAll("main table")]; (t.find(x => /Delivery core/.test(x.textContent) && !/May use/.test(x.querySelector("thead")?.textContent || "")) || t[0]).setAttribute("data-plans", 1);
    t.find(x => /May use/.test(x.querySelector("thead")?.textContent)).setAttribute("data-orgs", 1); });
  await L.shoot(p, "d13-platform", { clip: { from: ["main h2", "Plans"], to: ["main [data-orgs]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-plans]", n: 1, pad: 3, wide: true }, { sel: "main [data-orgs]", n: 2, pad: 3, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
