const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, process.argv[2], 3000);
  console.log(await p.evaluate((s) => [...document.querySelectorAll(s)].slice(0, 12).map(e => e.tagName + "." + e.className + " > " + [...e.children].map(c => c.tagName + "." + c.className).join(", ")).join("\n"), process.argv[3]));
  await L.done();
})();
