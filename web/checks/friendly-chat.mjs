// Run with node --test web/checks/friendly-chat.mjs (no dashboard or API key required).
import test from "node:test";
import assert from "node:assert/strict";
import { ConversationService } from "../public/friendly-chat/conversationService.js";
import { ConnectionState, GatewayEvents } from "../public/friendly-chat/contracts.js";

async function fixture() {
  const events = new Map();
  const requests = [];
  const gateway = {
    subscribeConnection(fn) { fn(ConnectionState.OPEN); return () => {}; },
    subscribe(name, fn) { events.set(name, fn); return () => events.delete(name); },
    async connect() {},
    async createSession() { return "current"; },
    async attachFile(session, file) {
      requests.push([session, file.name]);
      return "@file:staged/report.csv";
    },
    async sendPrompt(session, text) { requests.push([session, text]); },
    disconnect() {},
  };
  const service = new ConversationService(gateway);
  await service.start();
  return { service, gateway, requests, events };
}

test("normal prompts still stream, complete and reset", async () => {
  const { service, requests, events } = await fixture();
  assert.equal(await service.send("   "), false);
  assert.equal(await service.send("  مرحبًا "), true);
  assert.equal(await service.send("repeat"), false);
  assert.deepEqual(requests, [["current", "مرحبًا"]]);
  events.get(GatewayEvents.MESSAGE_DELTA)({ payload: { text: "hello" } });
  assert.equal(service.snapshot.messages.at(-1).streaming, true);
  events.get(GatewayEvents.MESSAGE_COMPLETE)({ payload: { text: "أهلاً" } });
  assert.equal(service.snapshot.messages.at(-1).content, "أهلاً");
  assert.equal(service.snapshot.busy, false);
  await service.newConversation();
  assert.deepEqual(service.snapshot.messages, []);
  service.dispose();
  assert.equal(events.size, 0);
});

test("stage only on send and keep the internal file path out of the transcript", async () => {
  const { service, requests } = await fixture();
  const file = { name: "التقرير.csv" };
  assert.equal(await service.send("", file), false);
  assert.equal(requests.length, 0);
  const sent = service.send("Review", file);
  assert.equal(await service.send("Duplicate", file), false);
  assert.equal(await sent, true);
  assert.deepEqual(requests, [["current", file.name], ["current", "@file:staged/report.csv\nReview"]]);
  assert.equal(service.snapshot.messages[0].content, "📎 التقرير.csv\nReview");
});

test("failed staging never sends an incomplete prompt", async () => {
  const { service, gateway, requests } = await fixture();
  gateway.attachFile = async () => { throw new Error("upload failed"); };
  assert.equal(await service.send("Review", { name: "report.csv" }), false);
  assert.equal(service.snapshot.error, "upload failed");
  assert.equal(service.snapshot.busy, false);
  assert.deepEqual(service.snapshot.messages, []);
  assert.deepEqual(requests, []);
});

import { skillOptions } from "../public/friendly-chat/hermesGatewayAdapter.js";

test("skill picker excludes aliases, built-ins and quick commands", () => {
  const catalog = {
    pairs: [["/help", "help"], ["/custom", "exec"], ["/excel", "data"], ["/pdf", "docs"]],
    canon: { "/help": "/help", "/custom": "/custom", "/x": "/help" },
    skills: { "/excel": {}, "/pdf": { usage: 5 }, "/custom": {}, "/X": {}, "/bad name": {} },
  };
  assert.deepEqual(skillOptions(catalog).map(s => s.command), ["/pdf", "/excel"]);
  assert.deepEqual(skillOptions({ ...catalog, skills: undefined, skill_count: 2 }).map(s => s.command), ["/excel", "/pdf"]);
  assert.deepEqual(skillOptions({ pairs: [], canon: {}, skills: {}, skill_count: 0 }), []);
  assert.throws(() => skillOptions({ pairs: [], canon: {} }));
});

test("listing skills does not run them and the expansion stays out of the transcript", async () => {
  const { service, gateway, requests } = await fixture();
  gateway.listSkills = async () => [{ command: "/excel" }];
  gateway.expandSkill = async (...args) => { requests.push(args); return "expanded"; };
  await service.listSkills();
  assert.deepEqual(requests, []);
  assert.equal(await service.send("/excel تحليل", { name: "data.csv" }, "/excel"), true);
  assert.deepEqual(requests, [
    ["current", "/excel", "تحليل"], ["current", "data.csv"],
    ["current", "@file:staged/report.csv\nexpanded"],
  ]);
  assert.equal(service.snapshot.messages[0].content, "📎 data.csv\n/excel تحليل");
});

test("a failed or mismatched skill never sends a partial request", async () => {
  const { service, gateway, requests } = await fixture();
  gateway.expandSkill = async () => { throw new Error("missing skill"); };
  assert.equal(await service.send("/help text", null, "/pdf"), false);
  assert.equal(await service.send("/pdf text", { name: "file" }, "/pdf"), false);
  assert.deepEqual(requests, []);
  assert.equal(service.snapshot.busy, false);
  assert.equal(service.snapshot.error, "missing skill");
  assert.deepEqual(service.snapshot.messages, []);
});
