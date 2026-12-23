const { ask, open, snap, L } = require("./asst.cjs");
(async () => {
  const p = await L.page(null, { width: 1280, height: 1150 }, 2);
  await open(p, null, null);
  await ask(p, "Show me the delivery status of Project ABC");
  await ask(p, "How does approval work?");
  await snap(p, "a01-visitor", { top: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
