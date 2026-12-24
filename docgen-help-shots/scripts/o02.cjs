const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 860 }, 1);
  await L.go(p, "organisation/general", 3000, "main");
  await p.locator("header button, header a, nav button", { hasText: "Documentation Pipeline" }).first().click().catch(() => console.log("no switch")); await p.waitForTimeout(2000);
  await L.go(p, "organisation/general", 3000, "main");
  const name = p.locator("main input").first(); await name.fill("Asha Digital");
  await p.locator("main input[type=file]").first().setInputFiles("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/files/logo.png"); await p.waitForTimeout(1500);
  const addr = p.locator("main input").nth(1); console.log("addr value", await addr.inputValue().catch(() => "?"));
  await p.locator("main button", { hasText: /^Save$/ }).click(); await p.waitForTimeout(2500);
  await L.go(p, "organisation/general", 3000, "main");
  console.log((await p.locator("main").innerText()).slice(0, 700));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
