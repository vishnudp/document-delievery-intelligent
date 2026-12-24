const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 860 }, 1);
  for (const r of ["organisation/general", "organisation/connections", "organisation/menu", "organisation/roles", "platform/organisations", "platform/models"]) {
    await L.go(p, r, 3000, "main"); await p.screenshot({ path: `/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_o_${r.replace("/", "_")}.png`, fullPage: true });
    console.log(r, (await p.locator("main").innerText()).slice(0, 200).replace(/\n/g, " | ")); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
