const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 900 }, 1);
  for (const r of ["ws-{ws}/delivery/engineering", "ws-{ws}/delivery/operations"]) {
    await L.go(p, r, 9000, "main"); await p.screenshot({ path: `/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_n_${r.split("/").pop()}.png`, fullPage: true });
    console.log("==", r, "\n", (await p.locator("main").innerText()).slice(0, 1500).replace(/\n+/g, " | ")); }
  await L.go(p, "ws-{ws}/requirements/meetings", 3000, "main");
  await p.locator("main button", { hasText: "Record a meeting" }).click(); await p.waitForTimeout(1500);
  console.log("== FORM\n", await p.evaluate(() => { const d = document.querySelector("dialog[open], [role=dialog]") || document.querySelector("main"); return d.innerText.slice(0, 1200) + "\nINPUTS:" + [...d.querySelectorAll("input,select,textarea")].map(e => e.tagName + "/" + (e.type||"") + "=" + (e.closest("label")?.innerText.split("\n")[0] || e.placeholder || "")).join(" ; "); }));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
