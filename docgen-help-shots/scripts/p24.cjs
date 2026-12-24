const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/features", 3500, "main h1");
  const cbs = p.locator("main table tbody input[type=checkbox]"); for (let i = 0; i < await cbs.count(); i++) await cbs.nth(i).check();
  await p.waitForTimeout(800);
  await p.evaluate(() => { const c = [...document.querySelectorAll("main table tbody input[type=checkbox]")]; c[0].setAttribute("data-c1", 1); c[c.length - 1].setAttribute("data-c2", 1);
    document.querySelectorAll("button").forEach(b => { if (/Ask the assistant/.test(b.textContent)) b.style.visibility = "hidden"; }); });
  await L.shoot(p, "09a-publish", { clip: { from: ["body"], to: ["main table"], pad: 0, padB: 40 },
    marks: [{ sel: "main [data-c1]", to: { sel: "main [data-c2]" }, n: 1, pad: 5 }, { sel: "main button", text: "Show selected in the docs site", n: 2, pad: 3, side: "top" }, { sel: "main a, main button", re: "^Open docs site", n: 3, pad: 3, side: "bottom" }] });
  await p.locator("main button", { hasText: "Show selected in the docs site" }).click(); await p.waitForTimeout(2500);
  const dlg = p.locator("dialog[open], [role=dialog]").first(); console.log("DIALOG", (await dlg.innerText()).slice(0, 800));
  console.log(await dlg.evaluate(r => [...r.querySelectorAll("button")].map(b => b.textContent.trim()).join(" | ")));
  await dlg.locator("button").filter({ hasText: /^Show/ }).first().click(); await p.waitForTimeout(3000);
  console.log("after show:", (await p.locator("main").innerText()).match(/.{0,80}docs site.{0,80}/g)?.slice(0, 3));
  const href = await p.locator("main a", { hasText: /^Open docs site/ }).first().getAttribute("href"); console.log("href", href);
  const pop = await p.context().newPage(); await pop.setViewportSize({ width: 1475, height: 950 });
  await pop.goto(new URL(href, p.url()).href, { waitUntil: "domcontentloaded" }); await pop.waitForTimeout(5000); console.log("docs url", pop.url());
  await pop.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/09b-docs.png" });
  console.log((await pop.locator("body").innerText()).slice(0, 600));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
