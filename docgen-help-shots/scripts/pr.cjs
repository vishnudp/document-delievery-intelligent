const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/devops", 3000);
  const s = p.locator("main select[aria-label='Release to check']"); console.log(await s.locator("option").allTextContents());
  await s.selectOption({ index: 1 }); await p.waitForTimeout(2500);
  console.log(await p.evaluate(() => { const h = [...document.querySelectorAll("main h2")].find(h => h.textContent.startsWith("Release readiness")); let out = "", n = h; while (n && !(n !== h && n.tagName === "H2" && n.textContent === "Deployments")) { out += n.outerHTML.replace(/ class="[^"]*"/g, "").slice(0, 1500) + "\n"; n = n.nextElementSibling; } return out.slice(0, 5000) + "\nPARENT kids " + h.parentElement.children.length; }));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
