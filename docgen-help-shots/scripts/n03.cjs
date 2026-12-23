const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/requirements/meetings", 3000, "main");
  await p.locator("main button", { hasText: "Record a meeting" }).click(); await p.waitForTimeout(1500);
  const lab = (t) => p.locator("main label", { hasText: t });
  await lab("Title").locator("input").fill("Discovery workshop: event reminders");
  await lab("Kind").locator("select").selectOption("discovery");
  await lab("Held on").locator("input").fill("2026-12-18");
  await lab("Attendees").locator("input").fill("demo.pm, demo.dev, demo.qa");
  await lab("Notes").locator("textarea").fill([
    "demo.pm: Learners miss events because they forget them.",
    "Must: The system shall send a reminder 24 hours before an event starts.",
    "AC: The reminder names the event, its start time and its link.",
    "Should: Learners can turn reminders off for one event or for all events.",
    "As a learner, I want to see my registrations in one list so that I can plan my week.",
    "Could: Reminders can also go by SMS.",
    "Question: Do reminders go to learners who registered less than 24 hours before the start?",
    "Decision: Reminders are sent by email first; SMS comes later.",
  ].join("\n"));
  const btns = await p.locator("main button").allInnerTexts(); console.log(btns.filter(b => /save|add|record/i.test(b)).join(" | "));
  await p.locator("main button", { hasText: /^(Save meeting|Save|Add meeting|Add)$/ }).first().click(); await p.waitForTimeout(3000);
  await L.go(p, "ws-{ws}/requirements/meetings", 3000, "main");
  console.log((await p.locator("main").innerText()).slice(0, 1500));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
