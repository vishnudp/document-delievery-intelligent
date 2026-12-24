const L = require("./lib.cjs");
(async () => {
  const p = await L.page(process.env.U || "demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, process.argv[2], 3500, process.env.READY || "main h1, main h2");
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h1,main h2,main h3,main button,main select,main input,main summary, main a")].filter(e => e.offsetParent).map(e => e.tagName + " | " + (e.getAttribute("aria-label") || e.placeholder || e.textContent).trim().slice(0, 70) + " @" + Math.round(e.getBoundingClientRect().y + scrollY)).slice(0, 80).join("\n")));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
