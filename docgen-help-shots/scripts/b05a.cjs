const L = require("./lib.cjs");
(async () => {
  let p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/decisions", 4000, "main button");
  await L.shoot(p, "d07a-register", { clip: { from: ["header"], to: ["main *", "#5"], pad: 0, padB: 40 },
    marks: [{ sel: "header a, header button, nav a, nav button", re: "^Decisions\\s*\\d+$", n: 1, pad: 3, side: "bottom" }, { sel: "main button", text: "Open", n: 2, pad: 3, to: { sel: "main button", text: "All" } },
      { sel: "main *", re: "^#19\\s*Q4 2026 does not fit", n: 3, pad: 3, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
