const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-09828575-d14b-40b6-a858-75f0f9059da3/delivery", 3500, "main h1, main h2");
  await L.shoot(p, "d01a-off", { clip: { from: ["header"], to: ["main button", "Open the settings to switch it on"], pad: 0, padB: 40 },
    marks: [{ sel: "header a", text: "Delivery Intelligence", n: 1, pad: 3, side: "bottom" }, { sel: "main button", text: "Open the settings to switch it on", n: 2, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: "Open the settings to switch it on" }).click(); await p.waitForTimeout(2500);
  const row = p.locator("main tr", { hasText: "module.delivery.enabled" }).first();
  await row.scrollIntoViewIfNeeded(); await row.locator("button", { hasText: "Change" }).click(); await p.waitForTimeout(800);
  await row.locator("select").first().selectOption({ label: "On" }).catch(async () => console.log(await row.innerHTML()));
  await p.evaluate(() => { const r = [...document.querySelectorAll("main tr")].find(r => /module\.delivery\.enabled/.test(r.textContent)); r.setAttribute("data-dc", 1); const t = r.closest("table"); t.setAttribute("data-mt", 1); });
  await L.shoot(p, "d01b-switch", { clip: { from: ["main [data-mt]"], to: ["main [data-dc]"], pad: 34, padB: 60 },
    marks: [{ sel: "main [data-dc] select", n: 1, pad: 3 }, { sel: "main [data-dc] button", re: "^Save", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
