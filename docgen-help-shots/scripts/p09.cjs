const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.locator("main button, main a", { hasText: /^Expand all$/ }).first().click(); await p.waitForTimeout(1500);
  await p.evaluate(() => {
    const t = [...document.querySelectorAll("main table")].find(x => [...x.querySelectorAll("th")].some(h => h.textContent.trim() === "Confluence")); t.setAttribute("data-ct", 1);
    const cb = t.querySelectorAll("input[type=checkbox]"); cb[0].setAttribute("data-c1", 1); cb[cb.length - 1].setAttribute("data-c2", 1);
    const rows = t.querySelectorAll("tbody tr"); const fi = [...t.querySelectorAll("th")].findIndex(h => /Found because/.test(h.textContent));
    rows[0].children[fi].setAttribute("data-f1", 1); rows[rows.length - 1].children[fi].setAttribute("data-f2", 1);
    const h = [...document.querySelectorAll("main *")].find(e => e.children.length === 0 && e.textContent.trim() === "Swagger and Postman for every feature"); h.setAttribute("data-sw", 1);
    const hs = [...document.querySelectorAll("main *")].filter(e => e.children.length === 0 && e.textContent.trim() === "Swagger and Postman for this feature"); hs[hs.length - 1].setAttribute("data-swf", 1);
  });
  await L.shoot(p, "04b-sources", { clip: { from: ["main [data-ct]"], to: ["main [data-ct]"], pad: 60, padB: 20 },
    marks: [{ sel: "main [data-c1]", to: { sel: "main [data-c2]" }, n: 1, pad: 5 }, { sel: "main [data-f1]", to: { sel: "main [data-f2]" }, n: 2, pad: 3, side: "right", wide: true }] });
  await L.shoot(p, "04d-swagger", { clip: { from: ["main [data-sw]"], to: ["main input[placeholder='Swagger or Postman link']"], pad: 24, padB: 24 },
    marks: [{ sel: "main input[placeholder='Swagger or Postman link']", n: 1, pad: 3 }, { sel: "main button", text: "Add link", n: 2, pad: 3, side: "top" }, { sel: "main label.file-btn", text: "Upload Swagger or Postman file", n: 3, pad: 3, side: "top" }] });
  await L.shoot(p, "04c-confirm", { clip: { from: ["main [data-swf]"], to: ["main button", "Confirm sources"], pad: 24, padB: 40 },
    marks: [{ sel: "main button", text: "Confirm sources", n: 1, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
