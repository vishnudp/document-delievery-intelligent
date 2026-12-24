const L = require("./lib.cjs");
(async () => {
  const p = await L.page(process.env.U || "demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, process.argv[2], 3000, process.env.READY || "main h2");
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h2,main h3,main [role=tab],main button,main select,main input,main summary")].filter(e => e.offsetParent).map(e => e.tagName+"."+String(e.className.baseVal??e.className).slice(0,30)+" | "+(e.getAttribute("aria-label")||e.placeholder||e.textContent.trim()).slice(0,60)+" @"+Math.round(e.getBoundingClientRect().y+scrollY)).join("\n")));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})();
