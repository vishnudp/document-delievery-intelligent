const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 900 }, 1);
  await L.go(p, "organisation/assistant", 4000, "main h2, main h3");
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h2, main h3, main summary")].map(h => h.tagName + " " + h.textContent.trim().slice(0, 60)).join("\n")));
  await p.evaluate(() => { const t = document.querySelector("main table"); t && t.setAttribute("data-t1", 1); });
  await L.shoot(p, "a07-admin", { clip: { from: ["header"], to: ["main [data-t1]"], pad: 0, padB: 30 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
