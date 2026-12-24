const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 900 }, 1);
  for (const r of ["requirements", "ws-{ws}/requirements", "ws-{ws}/requirements/meetings", "ws-{ws}/delivery/requirements", "ws-{ws}/delivery/engineering", "ws-{ws}/delivery/devops", "ws-{ws}/delivery/production"]) {
    await L.go(p, r, 3500, "main"); const n = r.replace(/[{}\/]/g, "_");
    await p.screenshot({ path: `/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_n${n}.png`, fullPage: false });
    console.log("==", r, p.url().split("#")[1], "\n", (await p.locator("main").innerText()).slice(0, 500).replace(/\n+/g, " | ")); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
