const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/settings", 3000);
  const sels = p.locator("main select");
  await L.shoot(p, "d02-profile", { clip: { from: ["main h2", "How the project is run"], to: ["main button", "Save"], pad: 20, padB: 20 },
    marks: [{ sel: "main select", nth: 0, up: 1, wide: true, n: 1, pad: 3 }, { sel: "main select", nth: 1, up: 1, wide: true, n: 2, pad: 3, side: "above" }, { sel: "main select", nth: 2, up: 1, wide: true, n: 3, pad: 3, side: "above" },
      { sel: "main label", text: "Delivery manager", n: 4, pad: 4, wide: true, to: { sel: "main label", text: "Technical lead" } }, { sel: "main label", text: "QA lead", pad: 4, wide: true, to: { sel: "main label", text: "Resource manager" } }, { sel: "main button", text: "Save", n: 5, pad: 3, side: "right" }] });
  await L.go(p, "ws-{ws}/delivery/overview", 3000);
  await p.locator("main h2", { hasText: "Project data health" }).waitFor();
  await L.shoot(p, "d06-health", { clip: { from: ["main h2", "Project data health"], to: ["main summary", "Limitations"], pad: 24, padB: 20 },
    marks: [{ re: "^\\d+%\\s*good\\s*confidence", n: 1, pad: 3, wide: true }, { sel: "main button", text: "Check now", n: 2, pad: 3, side: "right" },
      { sel: "main th", text: "How it is calculated", n: 3, pad: 3, side: "right" }, { sel: "main h3", text: "Findings", n: 4, pad: 3 }] });
  await p.locator("details.profile > summary").click(); await p.waitForTimeout(1200);
  await L.shoot(p, "d12-account", { clip: { from: ["header"], to: ["header"], pad: 0, padB: 330 },
    marks: [{ re: "^My organisation\\s*Member", n: 1, pad: 4, wide: true }, { sel: "button", text: "Log out", n: 2, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
