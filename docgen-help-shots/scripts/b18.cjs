const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.locator("main input[aria-label='Effort file']").setInputFiles("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/files/effort.csv"); await p.waitForTimeout(3000);
  await p.evaluate(() => { for (const h of document.querySelectorAll("main h2")) { const t = h.textContent.trim();
    if (t === "Connectors" || t.startsWith("Write back")) h.parentElement.style.display = "none";
    if (t === "Conflicts") { let n = h.nextElementSibling; while (n && n.tagName !== "TABLE" && !n.querySelector("table")) n = n.nextElementSibling; n && n.setAttribute("data-cfl", 1); } }
    const b = [...document.querySelectorAll("main *")].find(e => e.children.length === 0 && /^project = LEARN/.test(e.textContent)); b && b.parentElement.setAttribute("data-js", 1);
    const t = [...document.querySelectorAll("main table")].find(t => /Outcome/.test(t.textContent) && /DDMD-99/.test(t.textContent)); t && t.setAttribute("data-ef", 1); });
  await L.shoot(p, "d30-import-more", { clip: { from: ["main h2", "Templates"], to: ["main [data-cfl]"], pad: 30, padB: 20 },
    marks: [{ sel: "main h2", text: "Templates", n: 1, pad: 3 }, { sel: "main [data-js]", n: 2, pad: 3 },
            { sel: "main [data-ef]", n: 3, pad: 2, wide: true }, { sel: "main [data-cfl]", n: 4, pad: 2, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
