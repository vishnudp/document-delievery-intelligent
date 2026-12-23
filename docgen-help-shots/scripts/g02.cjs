// 10b result, 10c actions under one result, 10d a prepared ticket
const L = require("./lib.cjs"); const G = require("./g01.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await G.open(p);
  await p.locator("main summary", { hasText: /^Partly implemented/ }).first().click(); await p.waitForTimeout(1200);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main summary")].find((x) => /^Partly implemented/.test(x.textContent.trim())); s.closest("details").setAttribute("data-grp", 1);
    const nx = [...document.querySelectorAll("main summary")].find((x) => /^No matching code/.test(x.textContent.trim())); nx?.setAttribute("data-next", 1); });
  await L.shoot(p, "10b-gap-result", { clip: { from: ["main summary", "Event Hub"], to: "[data-next]", pad: 16, padB: 14, max: 1500 }, after: async (p) => p.mouse.move(1470, 940) });
  // one result row with its buttons
  await p.evaluate(() => { const b = [...document.querySelectorAll("[data-grp] button")].find((x) => x.textContent.trim() === "Create ticket"); b.closest("tr, li, article, .gap-row, div[class]").closest("tr") ?.setAttribute("data-row", 1) ;
    if (!document.querySelector("[data-row]")) { let e = b; while (e && !(e.parentElement && e.parentElement.matches("[data-grp] > *, [data-grp] tbody, [data-grp] ul"))) e = e.parentElement; e?.setAttribute("data-row", 1); } });
  await L.shoot(p, "10c-actions", { element: "[data-row]", after: async (p) => p.mouse.move(1470, 940) });
  await p.locator("[data-row] button", { hasText: /^Create ticket$/ }).first().click(); await p.waitForTimeout(2500);
  const dlg = await p.locator("dialog[open], [role=dialog]").count();
  console.log("dialog", dlg);
  if (dlg) await L.shoot(p, "10d-ticket", { element: "dialog[open], [role=dialog]" });
  else { console.log(await p.evaluate(() => document.querySelector("main").innerText.slice(-1500))); }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
