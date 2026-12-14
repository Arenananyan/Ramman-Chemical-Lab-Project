// Drives the real desk and command router against the in-memory timed PWM Arduino.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {createInterface} = require("node:readline");
const path = require("node:path");
const {chromium} = require("playwright");

async function pumpDesk(t, pwm) {
  const root = path.resolve(__dirname, "..");
  const server = spawn(process.env.LAB_TEST_PYTHON || path.join(root, ".venv/bin/python"),
    ["-u", "tests/serve_cylinder_dry_run.py", "--port", "0", ...(pwm ? ["--pwm"] : [])], {cwd:root, stdio:["ignore", "pipe", "inherit"]});
  t.after(() => server.kill());
  const address = await new Promise((resolve, reject) => {
    const lines = createInterface({input:server.stdout});
    lines.on("line", line => {
      const address = line.match(/http:\/\/localhost:\d+\//);
      if (address) resolve(address[0]);
    });
    server.once("error", reject);
    server.once("exit", code => reject(new Error("Simulator exited with " + code)));
  });
  const browser = await chromium.launch({executablePath: process.env.LAB_CHROMIUM});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:1360, height:900}});
  page.setDefaultTimeout(6000);
  const errors = [], commands = [];
  page.on("pageerror", err => errors.push(err.message));
  page.on("request", req => {
    if (req.url().endsWith("/experiment/chat")) commands.push(req.postDataJSON().text);
  });
  // This setup has a USB pump but no printer connection.
  await page.route("**/experiment/status", route => route.fulfill({json:{printer_available:false, pump_configured:true}}));
  await page.goto(address);
  await page.waitForFunction(() => document.querySelector("#experiment-mode").value === "printer");
  assert.ok(await page.locator("#travel-speed").isHidden());
  return {page, commands, errors, address};
}

test("PWM form previews, approves, observes and interrupts timed runs", {timeout:35000}, async t => {
  const {page, commands, errors} = await pumpDesk(t, true);
  const preview = page.locator("#pwm-preview");
  await preview.waitFor();
  const duration = page.locator("#pwm-seconds");
  assert.equal(await duration.inputValue(), "");
  const approve = page.locator("#position-check button.primary");
  const reply = text => page.waitForResponse(r => r.url().endsWith("/experiment/chat") && r.request().postDataJSON().text === text);
  async function act(command, click) {
    const [response] = await Promise.all([reply(command), click()]);
    const data = await response.json();
    assert.ok(response.ok(), JSON.stringify(data));
    return data;
  }
  await page.locator("#pump-channel").selectOption("2");
  await page.locator("#pwm-direction").selectOption("reverse");
  await page.locator("#pwm-power").fill("101");
  await preview.click();
  assert.equal(await page.locator("#pwm-power").evaluate(input => input.validity.rangeOverflow), true);
  await page.locator("#pwm-power").fill("43");
  await page.locator("#pwm-seconds").fill("0");
  await preview.click();
  assert.equal(await page.locator("#pwm-seconds").evaluate(input => input.validity.rangeUnderflow), true);
  assert.equal(commands.length, 0);
  await duration.fill("0.125");
  await act("pump 2 run -43 0.125", () => preview.click());
  await approve.waitFor();
  const oldButtons = await page.locator("#position-check").evaluateHandle(card => [...card.querySelectorAll("button")]);
  const staleClicks = buttons => {
    const count = conversation.turns.length;
    buttons.forEach(button => button.click());
    return conversation.turns.length - count;
  };
  await page.locator("#new-chat").click();
  assert.equal(await oldButtons.evaluate(staleClicks), 0, "Old pump decisions must stay in their originating thread");
  await page.locator(".history-item").first().click();
  await act("cancel", () => page.locator("#position-check").getByRole("button", {name:"Cancel", exact:true}).click());
  await duration.fill("0.625");
  const plan = await act("pump 2 run -43 0.625", () => preview.click());
  assert.deepEqual([plan.phase, plan.pump_channel, plan.power_percent, plan.pulse_seconds], ["awaiting", 2, -43, .625]);
  await approve.waitFor();
  assert.equal(await oldButtons.evaluate(staleClicks), 0, "Old buttons cannot approve or cancel a replacement run for the same outlet");
  await oldButtons.dispose();
  await page.locator("#language-toggle").click();
  assert.equal(await page.locator("#position-check .card-meta").textContent(), "Հետ · 43% · 0.625 վ");
  // Only the values on the approval card should reach the controller.
  await page.locator("#pump-channel").selectOption("1");
  await page.locator("#pwm-direction").selectOption("forward");
  await page.locator("#pwm-power").fill("80");
  const accepted = await act("approve pump 2 run", () => approve.click());
  assert.deepEqual([accepted.phase, accepted.run_id, accepted.power_percent], ["pulsing", plan.run_id, -43]);
  await page.getByText(/Arduino-ն ընդունեց պոմպ 2-ի հրամանը/).waitFor();
  const [observed] = await Promise.all([reply("pump run status"), page.reload()]);
  const outcome = await observed.json();
  assert.equal(outcome.phase, "completed");
  assert.equal(commands.filter(c => c === "approve pump 2 run").length, 1);
  await page.locator("#language-toggle").click();
  for (const [channel, stop] of [[1, "pump 1 off"], [2, "pump off"]]) {
    await page.locator("#pump-channel").selectOption(String(channel));
    await page.locator("#pwm-power").fill("60");
    await page.locator("#pwm-seconds").fill("8");
    const run = await act("pump " + channel + " run 60 8", () => preview.click());
    await act("approve pump " + channel + " run", () => approve.click());
    await act(stop, () => page.locator(stop === "pump off" ? "#pump-off" : "#manual-pump-off").click());
    const complete = await (await reply("pump run status")).json();
    assert.deepEqual([complete.phase, complete.run_id], ["cancelled", run.run_id]);
    await page.waitForFunction(() => !document.querySelector("#pwm-preview").disabled);
  }
  await page.locator("#pump-channel").selectOption("1");
  await page.locator("#pwm-power").fill("30");
  await page.locator("#pwm-until-off").check();
  assert.ok(await page.locator("#pwm-seconds").isDisabled());
  const continuous = await act("pump 1 run 30 until off", () => preview.click());
  assert.deepEqual([continuous.phase, continuous.pump_channel, continuous.power_percent, continuous.pulse_seconds],
    ["awaiting", 1, 30, null]);
  assert.equal(continuous.pump_token, undefined);
  assert.match(await page.locator("#position-check .card-meta").textContent(), /Until off/);
  const active = await act("approve pump 1 run", () => approve.click());
  assert.ok(active.pump_token);
  assert.deepEqual([active.phase, active.run_id], ["pulsing", continuous.run_id]);
  const approvedAt = performance.now();
  for (let heartbeat = 0; heartbeat < 5; heartbeat++) {
    const renewal = await page.waitForResponse(r => r.url().endsWith("/experiment/pump-keepalive"));
    assert.equal(renewal.request().postDataJSON().token, active.pump_token);
    assert.deepEqual(await renewal.json(), {active: true});
  }
  assert.ok(performance.now() - approvedAt > 2000, "Run must survive the board's two-second deadline");
  const running = await (await reply("pump run status")).json();
  assert.deepEqual([running.run_id, running.phase], [continuous.run_id, "pulsing"]);
  const stopped = await act("pump 1 off", () => page.locator("#manual-pump-off").click());
  assert.match(stopped.messages.at(-1).text, /confirmed.*pump 1.*stopped/i);
  const finished = await (await reply("pump run status")).json();
  assert.deepEqual([finished.run_id, finished.phase], [continuous.run_id, "cancelled"]);
  await page.waitForFunction(() => !document.querySelector("#pwm-preview").disabled);
  await page.locator("#pwm-until-off").uncheck();
  assert.ok(await duration.isEnabled());
  await duration.fill("");
  await page.locator("#language-toggle").click();
  const shorthand = await act("pump 1 run 30", () => preview.click());
  assert.deepEqual([shorthand.phase, shorthand.pulse_seconds, shorthand.pump_token], ["awaiting", null, undefined]);
  await page.locator(".chat-turn").last().getByText(/Գործարկե՞լ պոմպ 1-ը առաջ ուղղությամբ՝ 30%/).waitFor();
  await page.locator("#language-toggle").click();
  await page.locator(".chat-turn").last().getByText(/Start pump 1 forward at 30% until you type off\?/).waitFor();
  const approved = await act("approve pump 1 run", () => approve.click());
  assert.equal(approved.phase, "pulsing");
  assert.ok(approved.pump_token);
  const renewal = await page.waitForResponse(r => r.url().endsWith("/experiment/pump-keepalive"));
  assert.deepEqual(await renewal.json(), {active: true});

  // Hold an unrelated read to check that a typed stop bypasses the outstanding request.
  const held = Promise.withResolvers();
  await page.route("**/experiment/chat", async route => {
    if (route.request().postDataJSON().text === "status") await held.promise;
    await route.continue();
  });
  const input = page.locator("#chat-input");
  await input.fill("status");
  const reading = reply("status");
  await input.press("Enter");
  await page.waitForFunction(() => document.querySelector("#send").disabled);
  try {
    await input.fill("off");
    assert.ok(await page.locator("#send").isEnabled());
    const stop = await act("off", () => input.press("Enter"));
    assert.match(stop.messages.at(-1).text, /confirmed stop for all pumps/i);
    assert.equal(await page.locator("#chat-log .user-message").last().innerText(), "off");
    await input.press("ArrowUp");
    assert.equal(await input.inputValue(), "off");
    const ended = await (await reply("pump run status")).json();
    assert.deepEqual([ended.phase, ended.run_id], ["cancelled", shorthand.run_id]);
  } finally { held.resolve(); }
  assert.ok((await reading).ok());
  assert.deepEqual(errors, []);
});

async function waterDropDesk(t, pwm) {
  const {page, commands, errors, address} = await pumpDesk(t, pwm);
  const launcher = page.locator("#dispense-water-drop");
  const form = page.locator("#water-drop-form");
  const channel = form.locator("#water-drop-channel");
  const power = form.locator("#water-drop-power");
  const seconds = form.locator("#water-drop-seconds");
  const preview = form.locator("#water-drop-preview");
  const reply = text => page.waitForResponse(response => response.url().endsWith("/experiment/chat") &&
    response.request().postDataJSON().text === text);
  async function open(outlet) {
    await launcher.waitFor();
    if (!await form.isVisible()) await launcher.click();
    await form.waitFor();
    await channel.selectOption(String(outlet));
  }
  async function act(text, control) {
    const [response] = await Promise.all([reply(text), control.click()]);
    const result = await response.json();
    assert.ok(response.ok(), JSON.stringify(result));
    return {request: response.request().postDataJSON(), result};
  }
  async function invalid() {
    const before = commands.length;
    assert.equal(await form.evaluate(node => node.checkValidity()), false);
    await form.evaluate(node => node.requestSubmit());
    await page.waitForFunction(() => !document.querySelector("#send").disabled);
    assert.equal(commands.length, before);
  }
  return {page, address, commands, errors, open, launcher, form, channel, power, seconds, preview, act, invalid};
}

test("water drops keep forward power and duration per outlet and require a separate single-use approval",
  {timeout: 45000}, async t => {
  const {page, address, commands, errors, open, launcher, form, channel, power, seconds, preview, act, invalid} =
    await waterDropDesk(t, true);
  await open(1);
  assert.equal(await power.inputValue(), "");
  assert.equal(await seconds.inputValue(), "");
  await invalid();
  await channel.selectOption("2");
  assert.equal(await power.inputValue(), "");
  assert.equal(await seconds.inputValue(), "");
  await power.fill("42");
  await invalid();
  await seconds.fill("0.0005");
  await invalid();
  await seconds.fill("0.275");
  await power.fill("42.2");
  await invalid();
  await power.fill("-42");
  await invalid();
  await power.fill("42");
  const command = "pump 2 run 42 0.275";
  const plan = await act(command, preview);
  assert.deepEqual([plan.result.phase, plan.result.pump_channel, plan.result.power_percent, plan.result.pulse_seconds],
                   ["awaiting", 2, 42, .275]);
  assert.deepEqual(commands, [command]);
  const card = page.locator("#position-check");
  const cancelled = await act("cancel", card.getByRole("button", {name: "Cancel", exact: true}));
  assert.equal(cancelled.result.phase, "cancelled");
  assert.equal(cancelled.request.run_id, plan.result.run_id);
  assert.deepEqual(commands, [command, "cancel"]);
  await page.reload();
  await launcher.waitFor();
  if (!await form.isVisible()) await launcher.click();
  assert.equal(await channel.inputValue(), "2");
  assert.equal(Number(await power.inputValue()), 42);
  assert.equal(Number(await seconds.inputValue()), .275);
  await channel.selectOption("1");
  assert.equal(await power.inputValue(), "");
  assert.equal(await seconds.inputValue(), "");
  await channel.selectOption("2");
  const again = await act(command, preview);
  assert.notEqual(again.result.run_id, plan.result.run_id);
  const finished = page.waitForResponse(async response => response.url().endsWith("/experiment/chat") &&
    response.request().postDataJSON().text === "pump run status" && (await response.json()).phase === "completed");
  const approved = await act("approve pump 2 run", card.getByRole("button", {name: "Approve pump 2 run", exact: true}));
  assert.equal(approved.request.run_id, again.result.run_id);
  assert.equal(approved.result.phase, "pulsing");
  const complete = await (await finished).json();
  assert.equal(complete.run_id, again.result.run_id);
  assert.equal(commands.filter(text => text === "approve pump 2 run").length, 1);
  const replay = await page.request.post(new URL("/experiment/chat", address).href, {
    headers: {Origin: new URL(address).origin}, data: approved.request
  });
  assert.equal(replay.status(), 400);
  await open(2);
  await power.fill("100");
  await seconds.fill("0.1");
  const full = await act("pump 2 pulse 0.1", preview);
  assert.equal(full.result.phase, "awaiting");
  const pulsed = await act("approve pump 2 pulse", card.getByRole("button", {name: "Approve pump 2 pulse", exact: true}));
  assert.deepEqual([pulsed.result.phase, pulsed.request.run_id], ["completed", full.result.run_id]);
  assert.deepEqual(errors, []);
});

test("four-channel controller water drops use fixed power and reject out-of-range durations",
  {timeout: 30000}, async t => {
  const {page, commands, errors, open, channel, power, seconds, preview, act, invalid} = await waterDropDesk(t, false);
  await open(3);
  for (const outlet of ["4", "3"]) {
    await channel.selectOption(outlet);
    assert.equal(Number(await power.inputValue()), 100);
    assert.ok(await power.evaluate(input => input.readOnly || input.disabled));
    await seconds.fill("0.099");
    await invalid();
    await seconds.fill("2.001");
    await invalid();
  }
  await seconds.fill("0.275");
  const pulse = await act("pump 3 pulse 0.275", preview);
  assert.deepEqual([pulse.result.phase, pulse.result.pump_channel, pulse.result.pulse_seconds], ["awaiting", 3, .275]);
  assert.deepEqual(commands, ["pump 3 pulse 0.275"]);
  const approved = await act("approve pump 3 pulse", page.getByRole("button", {name: "Approve pump 3 pulse", exact: true}));
  assert.deepEqual([approved.result.phase, approved.request.run_id], ["completed", pulse.result.run_id]);
  assert.deepEqual(errors, []);
});
