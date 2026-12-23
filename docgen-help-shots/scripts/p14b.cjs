const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.evaluate(() => { const h = [...document.querySelectorAll("main *")].filter(e => e.children.length === 0 && e.tagName !== "TH" && e.textContent.trim() === "Decision").pop(); h.setAttribute("data-dec", 1); });
  await L.shoot(p, "06b-approve", { clip: { from: ["main [data-dec]"], to: ["main button", "Approve"], pad: 30, padB: 40 },
    marks: [{ sel: "main textarea", n: 1, pad: 3 }, { sel: "main button", text: "Approve", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
