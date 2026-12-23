const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main select").first().selectOption({ label: "local-fast (qwen3:4b)" }); await p.waitForTimeout(800);
  await L.shoot(p, "07-write", { clip: { from: ["main h1"], to: ["main button", "Run again: generate documents"], pad: 70, padB: 40 },
    marks: [{ sel: "main select", n: 1, pad: 3 }, { sel: "main button", re: "generate documents$", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
