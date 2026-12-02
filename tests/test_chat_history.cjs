"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const history = require("../webcams/chat-history.js");

class Storage {
  data = new Map();
  get length() { return this.data.size; }
  key(index) { return [...this.data.keys()][index] ?? null; }
  getItem(key) { return this.data.get(key) ?? null; }
  setItem(key, value) { this.data.set(key, String(value)); }
  removeItem(key) { this.data.delete(key); }
}

test("migrates the active old conversation once and keeps a preview with its original request", () => {
  const local = new Storage(), session = new Storage();
  session.setItem("rammanWorkspace", JSON.stringify({active: 1, entries: [
    {title: "another thread", mode: "simulation", messages: [{role: "You", text: "another thread"}]},
    {title: "move 1 2 3", mode: "printer", phase: "awaiting", runId: "abc", messages: [
      {role: "You", text: "What is stereo vision?"}, {role: "Lab assistant", text: "It uses two views."},
      {role: "You", text: "move 1 2 3"}, {role: "Printer", text: "Preview only"},
      {role: "You", text: "Can you explain?"}, {role: "Lab assistant", text: "Yes."}
    ], summary: "Yes."}
  ]}));
  const first = history.load(local, session);
  assert.equal(first.entries.length, 2);
  assert.equal(first.active.title, "What is stereo vision?");
  assert.equal(first.active.turns.length, 3);
  assert.equal(first.active.turns.at(-1).messages.length, 1);
  assert.equal(first.active.approvalTurnId, first.active.turns[1].id);
  assert.equal(first.active.runId, "abc");
  assert.equal(session.getItem("rammanWorkspace"), null);
  assert.deepEqual(history.load(local, session), first);
});

test("keeps pending message, capture metadata and empty-chat selection on reload", () => {
  const local = new Storage(), session = new Storage();
  const thread = history.create("printer");
  const capture = history.createTurn("capture pair", "Capture pair");
  capture.capture = {capture_id: "pair1"};
  thread.turns.push(capture);
  history.save(local, thread);
  session.setItem(history.activeKey, thread.id);
  assert.deepEqual(history.load(local, session).active.turns, [capture]);
  session.setItem(history.activeKey, "");
  assert.equal(history.load(local, session).active, undefined);
});

test("deletes exactly the selected chat and selects the next or previous neighbor", () => {
  const local = new Storage(), session = new Storage();
  const threads = Array.from({length: 3}, (_, i) => Object.assign(history.create("simulation"), {createdAt: 3-i}));
  threads.forEach(thread => history.save(local, thread));
  const secondId = threads[1].id, thirdId = threads[2].id;
  const next = history.remove(local, threads, threads[1]);
  assert.equal(next.id, thirdId);
  session.setItem(history.activeKey, next.id);
  const restored = history.load(local, session);
  assert.equal(restored.active.id, thirdId);
  assert.deepEqual(restored.entries.map(entry => entry.id), threads.map(entry => entry.id));
  assert.ok(restored.entries.every(entry => entry.id !== secondId));
  assert.equal(history.remove(local, threads, next).id, threads[0].id);
  assert.equal(history.remove(local, threads, threads[0]), undefined);
  assert.equal(history.load(local, session).entries.length, 0);
});

test("assistant context contains only preceding textual turns in the owning chat", () => {
  const thread = history.create("printer");
  const turn = history.createTurn("capture pair", "Capture pair");
  Object.assign(turn, {status: "done", capture: {frames: ["private"], token: "secret"},
    messages: [{role: "Camera", text: "Captured at noon"}]});
  const failed = Object.assign(history.createTurn("question", "question"), {status: "failed", error: "oops"});
  thread.turns.push(turn, failed, history.createTurn("later", "later"));
  assert.deepEqual(history.context(thread, failed), [
    {role: "user", text: "Capture pair"}, {role: "lab", text: "Captured at noon"}
  ]);
  for (const title of ["move home", "Please move home", "Can you move the head home?"]) {
    assert.equal(history.titleFor(title, "printer"), "Printer session");
  }
});


test("a delayed save from a second tab cannot restore a deleted thread", () => {
  const local = new Storage(), session = new Storage();
  const thread = history.create("printer");
  history.save(local, thread);
  const staleCopy = history.load(local, session).entries[0];
  history.remove(local, [thread], thread);
  staleCopy.turns.push(history.createTurn("status", "status"));
  history.save(local, staleCopy);
  assert.equal(local.getItem(history.prefix + thread.id), null);
  assert.deepEqual(history.load(local, session).entries, []);
});
