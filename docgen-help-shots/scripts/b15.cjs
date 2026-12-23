const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.evaluate(() => { const td = [...document.querySelectorAll("main td")].find(t => /^title:/.test(t.textContent.trim())); td && td.setAttribute("data-ch", 1); });
  await L.shoot(p, "d30-write-back", { clip: { from: ["main h2", "Write back to Jira and Azure DevOps"], to: ["main button", "Propose writing back"], pad: 30, padB: 30 },
    marks: [{ sel: "main h2", text: "Write back to Jira and Azure DevOps", n: 1, pad: 3 }, { sel: "main [data-ch]", n: 2, pad: 2, wide: true }, { sel: "main button", text: "Propose writing back", n: 3, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
