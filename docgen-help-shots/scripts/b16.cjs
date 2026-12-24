const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  const sys = () => p.locator("main select", { has: p.locator("option", { hasText: "Argo CD" }) }).first();
  const fld = (re) => p.locator("main label").filter({ hasText: re }).locator("input, select").first();
  const add = async (system, name, vals, sched, shot) => {
    await p.locator("main button", { hasText: "Add a connector" }).click(); await p.waitForTimeout(800);
    await sys().selectOption({ label: system }); await p.waitForTimeout(400);
    await fld(/^Name/).fill(name);
    for (const [k, v] of vals) await fld(new RegExp("^" + k)).fill(v);
    await fld(/^Schedule/).selectOption({ label: sched });
    if (shot) { await p.evaluate(() => { const s = [...document.querySelectorAll("main select")].find(s => [...s.options].some(o => o.text === "Argo CD")); let f = s; while (f && !f.querySelector("button[data-icon=check]")) f = f.parentElement; f.setAttribute("data-cf", 1); });
      await L.shoot(p, shot, { clip: { from: ["main [data-cf]"], to: ["main [data-cf]"], pad: 12, padB: 16 } }); }
    await p.locator("main button", { hasText: /^Save$/ }).click(); await p.waitForTimeout(1500);
  };
  await add("CI/CD (GitHub Actions)", "Deployments (GitHub Actions)", [["repo", "example-org/learn-portal"], ["workflow", "deploy.yml"], ["environments", "deploy-stg=staging, deploy-prod=production"]], "Every hour", "d19b-connector-form");
  await add("SonarQube", "Code quality", [["component", "learn-portal"]], "Every 6 hours");
  await add("CI/CD (Jenkins)", "Jenkins deploys", [["job", "learn/deploy"], ["environments", "deploy-uat=uat"]], "By hand only");
  await add("HR system (leave)", "HR system (leave)", [["weeks_ahead", "13"]], "Every day");
  for (const n of ["Deployments (GitHub Actions)", "Code quality", "Jenkins deploys", "HR system (leave)"]) {
    await p.locator("main tr", { hasText: n }).locator("button", { hasText: "Pull now" }).click(); await p.waitForTimeout(2500); }
  await p.locator("main tr", { hasText: "Deployments (GitHub Actions)" }).locator("button", { hasText: "Test" }).click(); await p.waitForTimeout(2500);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
