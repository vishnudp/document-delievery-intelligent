const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.locator("main button", { hasText: "Add a connector" }).click(); await p.waitForTimeout(1200);
  console.log(await p.evaluate(() => { const d = document.querySelector("dialog[open]") || document.querySelector("main form:last-of-type"); return d ? d.tagName + " " + d.outerHTML.replace(/<option[^>]*>([^<]*)<\/option>/g, "[$1]").replace(/ class="[^"]*"/g, "").slice(0, 4000) : "none"; }));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
