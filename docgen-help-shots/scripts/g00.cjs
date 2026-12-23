const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 860 }, 1);
  await L.go(p, "organisation/roles", 3000, "main");
  console.log(await p.evaluate(() => document.elementsFromPoint(700, 835).slice(0, 6).map((e) => { const s = getComputedStyle(e); return `${e.tagName}.${e.className} pos=${s.position} z=${s.zIndex} bg=${s.backgroundColor} h=${e.getBoundingClientRect().height}`; }).join("\n")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
