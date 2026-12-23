const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/overview", 3000);
  console.log(await p.evaluate(() => { const s = document.querySelector("main svg[aria-label^='Committed and finished']"); return [...s.querySelectorAll("*")].slice(0, 40).map((e) => e.tagName + "." + e.getAttribute("class")).join(" "); }));
  await L.done();
})();
