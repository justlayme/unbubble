// What the page shows of exports, and which answers of a search it takes. Run: npm test
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

globalThis.location ??= new URL("http://127.0.0.1:47613/");
let vite, x, Latest;
before(async () => {
  vite = await createServer({ configFile: false, logLevel: "error", appType: "custom", server: { middlewareMode: true, ws: false, watch: null }, optimizeDeps: { noDiscovery: true } });
  x = await vite.ssrLoadModule("/src/exportJobs.ts");
  ({ Latest } = await vite.ssrLoadModule("/src/latest.ts"));
});
after(() => vite.close());

const saved = (id) => ({ id, event: "export.saved", data: { path: `/${id}`, archive_id: "1" } });
const done = (id) => x.outcome(saved(id), id);
const shown = (jobs) => x.idOf(x.first(jobs)) ?? x.first(jobs).name;
const running = { name: "running", fraction: 0, message: "Preparing", stopping: false };
const none = new Set();
const goOn = (jobs, next) => x.wentOn(jobs, x.first(jobs), next);
const stopped = (id) => x.outcome({ event: "export.cancelled", data: {} }, id);

test("an export of another page doesn't take away how the last one ended", () => {
  let jobs = x.finished([running], done("a"));
  jobs = x.progressed(jobs, { fraction: 0.5, message: "Writing" });
  assert.equal(shown(jobs), "a");
  jobs = x.finished(jobs, done("b"));
  assert.equal(shown(jobs), "a");
  jobs = goOn(jobs, { name: "idle" });
  assert.equal(shown(jobs), "b");
  assert.equal(shown(goOn(jobs, { name: "idle" })), "idle");
});

test("what ended while the page was away is shown one after the other, and never twice", () => {
  const hello = { job: null, last_export: saved("b"), ended_exports: [saved("a"), saved("b")] };
  let jobs = x.connected(x.finished([], done("a")), hello, none);
  assert.deepEqual(jobs.map(x.idOf), ["a", "b"]);
  jobs = goOn(jobs, { name: "idle" });
  assert.deepEqual(x.connected(jobs, hello, new Set(["a"])).map(x.idOf), ["b"]); // asked before the helper knew
  assert.deepEqual(x.connected([], { job: null, last_export: saved("b") }, none).map(x.idOf), ["b"]); // an older helper
});

test("a lost connection is replaced by what happened to the export", () => {
  const lost = x.disconnected([done("a"), running]);
  assert.equal(x.first(lost.slice(1)).name, "failed");
  assert.deepEqual(x.connected(lost, { job: null, ended_exports: [saved("a"), saved("b")] }, none).map(x.idOf), ["a", "b"]);
  const goes = x.connected(lost, { job: { kind: "export", last: { event: "export.progress", data: { fraction: 0.4, message: "Writing" } } }, ended_exports: [] }, none);
  assert.deepEqual(goes.map((j) => j.name), ["saved", "running"]);
  assert.equal(goes[1].fraction, 0.4);
  assert.equal(x.first(x.connected(x.disconnected([running]), { job: null, ended_exports: [] }, none)).name, "failed"); // the helper was closed
});

test("an export that was just started comes first and stays, also while it stops", () => {
  let jobs = goOn([done("a"), done("b")], running);
  assert.deepEqual(jobs.map((j) => j.name), ["running", "saved"]);
  jobs = x.connected(jobs, { job: null, ended_exports: [saved("b")] }, new Set(["a"]));
  assert.equal(shown(jobs), "running");
  jobs = x.progressed(goOn(jobs, { ...running, stopping: true }), { fraction: 0.7, message: "Writing" });
  assert.equal(x.first(jobs).stopping, true);
  assert.deepEqual(x.finished(jobs, done("c")).map(x.idOf), ["c", "b"]);
});

test("a stopped export doesn't hide the one after it", () => {
  const missed = x.connected([], { job: null, ended_exports: [{ id: "a", event: "export.cancelled", data: {} }, saved("b")] }, none);
  for (const jobs of [missed, x.finished([stopped("a")], done("b")), x.finished([done("b")], stopped("a"))]) {
    assert.equal(shown(jobs), "b");
    assert.deepEqual(x.doneWith(jobs).sort(), ["a", "b"]);
    assert.deepEqual(goOn(jobs, { name: "idle" }), []); // "stopped" would now seem to be about b
  }
  const goes = x.progressed([stopped("a")], { fraction: 0.5, message: "Writing" });
  assert.equal(shown(goes), "running");
  assert.deepEqual(goOn(goes, { ...running, stopping: true }).map((j) => j.name), ["running"]);
  assert.equal(shown(x.finished(goes, done("b"))), "b");
  assert.equal(shown([stopped("a"), done("b"), running]), "b"); // the others keep their order
  assert.equal(shown([stopped("a")]), "a"); // alone, it is what there is to say
  assert.deepEqual(goOn([stopped("a")], running).map((j) => j.name), ["running"]);
});

test("going on takes away only what was shown", () => {
  const stops = { ...running, stopping: true };
  assert.deepEqual(x.wentOn([stopped("a"), done("b")], stopped("a"), { name: "idle" }).map(x.idOf), ["b"]); // b ended meanwhile
  assert.deepEqual(x.wentOn([done("a")], running, stops).map(x.idOf), ["a"]); // it was saved before it could be stopped
  assert.deepEqual(x.wentOn([done("a"), done("b")], done("a"), { name: "idle" }).map(x.idOf), ["b"]);
});

test("an answer to an earlier question is never taken", async () => {
  const latest = new Latest(), got = [], reply = {};
  const question = (name) => () => new Promise((resolve, reject) => (reply[name] = { resolve, reject }));
  const ask = (name, delay) => latest.ask(question(name), (a) => got.push(a), (e) => got.push(`failed ${e}`), delay);
  ask("old");
  latest.stop(); // the search was changed, and the next question isn't sent yet
  reply.old.resolve("old");
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(got, []);
  ask("first");
  ask("second");
  reply.second.resolve("second");
  reply.first.reject("first");
  ask("never", 5);
  latest.stop();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(reply.never, undefined);
  assert.deepEqual(got.filter((g) => g !== "second"), []);
  ask("last", 1);
  await new Promise((r) => setTimeout(r, 10));
  reply.last.resolve("last");
  await new Promise((r) => setTimeout(r, 1));
  assert.equal(got.at(-1), "last");
});
