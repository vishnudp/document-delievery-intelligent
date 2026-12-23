const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  await p.locator("main button", { hasText: "Add a connector" }).click(); await p.waitForTimeout(1000);
  const sys = p.locator("main select", { has: p.locator("option", { hasText: "SonarQube" }) }).first();
  for (const s of ["CI/CD (GitHub Actions)", "CI/CD (Jenkins)", "HR system (leave)"]) {
    await sys.selectOption({ label: s }); await p.waitForTimeout(400);
    console.log(s, await sys.evaluate((el) => { let f = el; while (f && !f.querySelector("button[data-icon=check], button")) f = f.parentElement; f = el.closest("form") || el.parentElement.parentElement.parentElement;
      return [...f.querySelectorAll("label")].map(l => l.textContent.trim() + " => " + [...l.querySelectorAll("input,select")].map(i => i.tagName + (i.placeholder ? "(" + i.placeholder + ")" : "") + (i.tagName === "SELECT" ? "[" + [...i.options].map(o => o.text).join("|") + "]" : "")).join(",")).join("\n  "); }));
  }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
