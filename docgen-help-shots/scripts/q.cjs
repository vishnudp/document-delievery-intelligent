const L = require("./lib.cjs");
(async () => { const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1); await L.go(p, "ws-{ws}", 3500, "main h1");
 console.log(await p.evaluate(() => [...document.querySelectorAll("main button, main select")].map(e => e.tagName + ":" + e.textContent.trim().slice(0, 60)).join("\n")));
 await L.done(); })();
