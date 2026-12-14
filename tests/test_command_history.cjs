"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const connectCommandHistory = require("../webcams/command-history.js");

function composer(turns) {
  const form = new EventTarget();
  const input = Object.assign(new EventTarget(), {
    form, value: "", selectionStart: 0, selectionEnd: 0,
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  });
  let keydown;
  form.addEventListener = (type, handler) => {
    assert.equal(type, "keydown");
    keydown = handler;
  };
  const reset = connectCommandHistory(input, () => turns);
  function edit(text, caret = text.length) {
    input.value = text;
    input.setSelectionRange(caret, caret);
    input.dispatchEvent(new Event("input"));
  }
  function press(key, options = {}) {
    const event = {key, target: input, preventDefault() { this.defaultPrevented = true; }, ...options};
    keydown(event);
    return Boolean(event.defaultPrevented);
  }
  return {input, edit, press, reset};
}

test("recalls typed turns in order and restores the original draft and caret", () => {
  const {input, edit, press} = composer([
    {command: "legacy typed", label: "legacy typed"},
    {command: "capture pair", label: "Capture pair"},
    {command: "internal", label: "internal", fromComposer: false},
    {command: "status", fromComposer: true}
  ]);
  edit("unfinished text", 4);
  assert.equal(press("ArrowDown"), false);
  assert.equal(press("ArrowUp"), true);
  assert.equal(input.value, "status");
  press("ArrowUp");
  press("ArrowUp");
  assert.equal(input.value, "legacy typed");
  press("ArrowDown");
  assert.equal(input.value, "status");
  press("ArrowDown");
  assert.equal(input.value, "unfinished text");
  assert.equal(input.selectionStart, 4);
  assert.equal(press("ArrowDown"), false);
});

test("edits and thread switches start a fresh history traversal", () => {
  const turns = [{command: "first thread", fromComposer: true}];
  const {input, edit, press, reset} = composer(turns);
  press("ArrowUp");
  edit("my edited command");
  assert.equal(press("ArrowDown"), false);
  press("ArrowUp");
  assert.equal(input.value, "first thread");
  press("ArrowDown");
  assert.equal(input.value, "my edited command");
  press("ArrowUp");
  turns.length = 0;
  reset();
  edit("");
  assert.equal(press("ArrowUp"), false);
  turns.push({command: "second thread", fromComposer: true});
  press("ArrowUp");
  assert.equal(input.value, "second thread");
});

test("preserves native editing, selection, composition and other controls' key events", () => {
  const {input, edit, press} = composer([{command: "status", fromComposer: true}]);
  edit("line one\nline two");
  assert.equal(press("ArrowUp"), false);
  edit("line one\nline two", 2);
  assert.equal(press("ArrowDown"), false);
  for (const option of ["ctrlKey", "shiftKey", "metaKey", "altKey", "isComposing"]) {
    assert.equal(press("ArrowUp", {[option]: true}), false);
  }
  assert.equal(press("ArrowUp", {target: {}}), false);
  press("ArrowUp", {defaultPrevented: true});
  assert.equal(input.value, "line one\nline two");
  input.setSelectionRange(0, 8);
  assert.equal(press("ArrowUp"), false);
  input.setSelectionRange(2, 2);
  assert.equal(press("ArrowUp"), true);
  assert.equal(input.value, "status");
});
