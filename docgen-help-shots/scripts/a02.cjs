const { ask, open, snap, L } = require("./asst.cjs");
const W = "ws-{ws}/delivery/";
const jobs = [
  ["demo.dm", "", ["Show me the delivery status"], "a08-choice", {}],
  ["demo.dm", W + "overview", ["Show me the current delivery status of my project"], "a02-status", { top: true }],
  ["demo.dm", W + "overview", ["Show DDMD-15"], "a09-item", {}],
  ["demo.pm", W + "overview", ["What is the budget of this project?", 'Change the sprint commitment and add task "Retry the payment call" to Sprint 3'], "a03-action", { at: 0 }],
  ["demo.dev", W + "work", ["Which tasks are assigned to me and what are their dependencies?"], "a04-mytasks", { top: true }],
  ["demo.dm", W + "plan", ["What changes should we make to our T-shirt sizing for next quarter?"], "a05-sizing", {}],
  ["demo.qa", W + "quality", ["Which defects are currently blocking release?"], "a06-defects", { top: true }],
  ["demo.dm", W + "team", ["Who is overloaded in the current sprint?"], "a08-chat-chart", { top: true }],
  ["demo.dm", W + "overview", ["What is the code quality?"], "a09-chat-cards", {}],
];
(async () => {
  const only = process.argv.slice(2);
  for (const [u, r, qs, name, o] of jobs) {
    if (only.length && !only.includes(name)) continue;
    const p = await L.page(u, { width: 1280, height: 1150 }, 2);
    await open(p, r, u);
    for (const q of qs) await ask(p, q);
    await snap(p, name, o);
  }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
