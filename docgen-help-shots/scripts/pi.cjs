const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.locator("main input[type=file]").first().setInputFiles("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/files/backlog.csv");
  await p.locator("main button", { hasText: "Upload and preview" }).click(); await p.waitForTimeout(4000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
