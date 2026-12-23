const L = require("./lib.cjs");
(async () => { const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1); await L.go(p, "ws-{ws}", 3500, "main h1");
 console.log(await p.evaluate(() => { const r = [...document.querySelectorAll("main tr, main [role=row], main li")].find(x => /Leaderboard for departments/.test(x.textContent)); return r ? r.outerHTML.slice(0, 1500) : "none"; }));
 await L.done(); })();
