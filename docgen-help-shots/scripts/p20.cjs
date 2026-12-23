const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("aside a, aside button, nav a, nav button", { hasText: "Generation engine" }).first().click(); await p.waitForTimeout(3000);
  await p.evaluate(() => { const t = document.querySelector("main table"); t.setAttribute("data-t", 1); const rows = [...t.querySelectorAll("tbody tr")]; const r = rows.find(x => /SRS/.test(x.textContent)); r.setAttribute("data-srs", 1); });
  await L.shoot(p, "07-write", { clip: { from: ["main h1"], to: ["main button", "Continue to step 14: Cross-document validation"], pad: 70, padB: 30 },
    marks: [{ sel: "main [data-srs] button", text: "Edit", n: 1, pad: 3, side: "top" }, { sel: "main [data-srs] button", text: "Regenerate", n: 2, pad: 3, side: "top" }, { sel: "main button", text: "Regenerate all 2", n: 3, pad: 3 }] });
  await p.locator("main [data-srs] button", { hasText: /^Regenerate$/ }).click(); await p.waitForTimeout(3000);
  const d = p.locator("dialog[open], [role=dialog]").first();
  await d.locator("select").first().selectOption({ index: 0 });
  await L.shoot(p, "07b-regenerate", { element: "dialog[open], [role=dialog]", marks: [{ sel: "dialog select, [role=dialog] select", n: 1, pad: 3 }, { sel: "dialog textarea, [role=dialog] textarea", n: 2, pad: 3 }, { sel: "dialog button, [role=dialog] button", re: "^Regenerate", n: 3, pad: 3 }] });
  console.log(await d.innerText());
  await d.locator("button", { hasText: /^Cancel$/ }).click();
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
