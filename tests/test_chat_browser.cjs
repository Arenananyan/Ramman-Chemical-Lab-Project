// Run against a running Lab Agents web server. All device/model endpoints are intercepted.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

test("command suggestions follow the mode and insert editable drafts by keyboard and mouse", async () => {
  const browser = await chromium.launch({executablePath: process.env.LAB_CHROMIUM});
  try {
    const page = await browser.newPage();
    const submitted = [];
    await page.route("**/experiment/**", route => {
      if (route.request().method() === "GET") return route.fulfill({json: {
        printer_available: true, pump_configured: true, live_available: true
      }});
      submitted.push(route.request().postDataJSON().text);
      return route.fulfill({json: {phase: "idle", messages: []}});
    });
    await page.goto(process.env.LAB_TEST_URL || "http://localhost:8769");
    const input = page.locator("#chat-input");
    const toggle = page.locator("#command-suggestions summary");
    await toggle.focus();
    await toggle.press("Enter");
    const first = page.locator("#demo-suggestions button").first();
    await toggle.press("Tab");
    assert.ok(await first.evaluate(button => button === document.activeElement));
    await first.press("Enter");
    assert.equal(await input.inputValue(), "start demo");
    assert.ok(await input.evaluate(field => field === document.activeElement));

    await page.locator("#experiment-mode").selectOption("printer");
    await toggle.click();
    assert.ok(await first.isHidden());
    const pump = page.locator("#pump-suggestions").getByText("pump 1 run 30", {exact: true});
    await pump.click();
    assert.equal(await input.inputValue(), "pump 1 run 30");
    assert.ok(await pump.isHidden());
    assert.deepEqual(submitted, []);
    await input.fill("pump status");
    await input.press("Enter");
    await page.waitForFunction(() => !document.querySelector("#send").disabled);
    assert.deepEqual(submitted, ["pump status"]);
  } finally { await browser.close(); }
});

test("simulation and live demos share the travel speed setting across reloads", async () => {
  const browser = await chromium.launch({executablePath: process.env.LAB_CHROMIUM});
  try {
    const page = await browser.newPage();
    await page.addInitScript(() => localStorage.setItem("ramman.captureSpeedMmS", "19"));
    let simulationOnly = false;
    await page.route("**/experiment/**", route => {
      if (route.request().method() === "GET") return route.fulfill({json: {
        simulation_only: simulationOnly, live_available: !simulationOnly, printer_available: !simulationOnly
      }});
      return route.fulfill({json: {phase: "idle", messages: []}});
    });
    const speed = page.getByLabel("Travel speed (mm/s)", {exact: true});
    await page.goto(process.env.LAB_TEST_URL || "http://localhost:8769");
    await speed.waitFor();
    assert.equal(await speed.inputValue(), "19");
    await speed.fill("21.5");
    await page.locator("#experiment-mode").selectOption("live");
    assert.equal(await speed.inputValue(), "21.5");
    // Supply replay frames without requiring access to a camera.
    await page.evaluate(() => { demoFrames = async () => ["left-test-frame", "right-test-frame"]; });
    await page.locator("#live-confirmed").check();
    const demo = () => page.waitForResponse(response => response.url().endsWith("/experiment/chat"));
    const [live] = await Promise.all([demo(), page.locator("#start-live").click()]);
    const liveRequest = live.request().postDataJSON();
    assert.deepEqual([liveRequest.mode, liveRequest.travel_speed_mm_s, liveRequest.verified_setup], ["live", 21.5, true]);
    await page.locator("#experiment-mode").selectOption("simulation");
    simulationOnly = true;
    await page.reload();
    await page.waitForFunction(() => document.getElementById("mode-setting").hidden);
    assert.equal(await speed.inputValue(), "21.5");
    await page.locator("#chat-input").fill("start experiment");
    const [sim] = await Promise.all([demo(), page.locator("#send").click()]);
    const simulated = sim.request().postDataJSON();
    assert.deepEqual([simulated.mode, simulated.travel_speed_mm_s], ["simulation", 21.5]);
  } finally { await browser.close(); }
});

test("mesh clearance resumes the originating preview and requires a separate move approval", async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const calls = [];
    const confirm = "clear mesh and retry preview";
    await page.route("**/experiment/**", async route => {
      if (route.request().method() === "GET") return route.fulfill({json: {printer_available: true}});
      const data = route.request().postDataJSON();
      calls.push(data);
      const response = {run_id: data.run_id, phase: "awaiting", messages: [{role: "Printer", text: data.text}]};
      if (data.text === "move home" || data.text === "start cylinder dry run") {
        Object.assign(response, {run_id: "mesh-" + calls.length, mesh_clear_required: true});
      } else if (data.text === "cancel") response.phase = "cancelled";
      else if (data.text === confirm && data.run_id === "mesh-1") response.run_id = "home-preview";
      else if (data.text === confirm) Object.assign(response, {run_id: "dry-preview", dry_stage: "prepare"});
      else throw Error("Unexpected command: " + data.text);
      await route.fulfill({json: response});
    });
    await page.goto(process.env.LAB_TEST_URL || "http://localhost:8769");
    await page.waitForFunction(() => !document.querySelector('option[value="printer"]').disabled);
    await page.locator("#experiment-mode").selectOption("printer");
    const send = async text => {
      await page.locator("#chat-input").fill(text);
      await page.locator("#chat-input").press("Enter");
    };
    const clear = page.getByRole("button", {name: "Clear mesh and retry preview", exact: true});
    const approve = page.getByRole("button", {name: "Approve move", exact: true});
    await page.getByLabel("Travel speed (mm/s)").fill("15");
    await send("move home");
    await clear.waitFor();
    await page.reload();
    await clear.waitFor();
    assert.equal(await approve.count(), 0);
    await page.getByLabel("Travel speed (mm/s)").fill("9");
    await clear.click();
    await approve.waitFor();
    assert.equal(await clear.count(), 0);
    assert.equal(calls[0].travel_speed_mm_s, 15);
    assert.equal(calls[1].travel_speed_mm_s, undefined);
    assert.equal(calls[1].run_id, "mesh-1");
    assert.equal(calls[1].thread_id, calls[0].thread_id);
    await page.getByRole("button", {name: "Cancel", exact: true}).click();
    await approve.waitFor({state: "detached"});
    await send("start cylinder dry run");
    await clear.waitFor();
    await page.getByRole("button", {name: "Cancel", exact: true}).click();
    await clear.waitFor({state: "detached"});
    assert.equal(calls[4].run_id, "mesh-4");
    await send("start cylinder dry run");
    await clear.click();
    await page.getByRole("button", {name: "Move to camera position"}).waitFor();
    assert.equal(calls[6].run_id, "mesh-6");
    assert.deepEqual(calls.map(c => c.text), ["move home", confirm, "cancel", "start cylinder dry run",
      "cancel", "start cylinder dry run", confirm]);
  } finally { await browser.close(); }
});

test("browser keeps pending replies, previews, chat retries and independent pump OFF scoped", async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport: {width: 1200, height: 780}});
    const base = process.env.LAB_TEST_URL || "http://localhost:8769";
    const calls = [], errors = [];
    const held = Promise.withResolvers();
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/camera-exposure", route => route.abort());
    const reply = (role, text) => ({run_id: null, phase: "idle", messages: [{role, text}]});
    await page.route("**/experiment/**", async route => {
      const path = new URL(route.request().url()).pathname;
      const data = route.request().postDataJSON() || {};
      calls.push({path, data});
      if (path === "/experiment/status") return route.fulfill({json: {
        assistant_engine: "test Codex", live_available: true, printer_available: true
      }});
      if (path === "/experiment/delete-thread") return route.fulfill({json: {deleted: true}});
      if (path === "/experiment/pump-keepalive") return route.fulfill({json: {active: true}});
      if (data.text === "move home") return route.fulfill({json: {
        ...reply("Printer", "Review X 100, Y 222, Z 200 mm at 30 mm/s."), phase: "awaiting", run_id: "preview-1"
      }});
      if (data.text === "pump on") return route.fulfill({json: {
        ...reply("Pump", "Arduino mock reports ON."), pump_token: "mock-lease"
      }});
      if (data.text === "pump off") return route.fulfill({json: reply("Pump", "Arduino mock reports OFF.")});
      if (data.text === "Can you explain?" && !data.chat_only) {
        return route.fulfill({status: 503, json: {retryable: true, error: "Mock CLI unavailable"}});
      }
      if (data.text === "Wait here") await held.promise;
      return route.fulfill({json: reply("Lab assistant", "Reply to " + data.text)});
    });

    await page.goto(base);
    await page.waitForFunction(() => !document.querySelector('option[value="printer"]').disabled);
    const send = async text => {
      await page.locator("#chat-input").fill(text);
      await page.locator("#chat-input").press("Enter");
    };
    const visible = locator => locator.waitFor({state: "visible", timeout: 6000});
    await page.locator("#experiment-mode").selectOption("printer");
    await send("move home");
    await visible(page.getByRole("button", {name: "Approve move", exact: true}));
    const moveThread = calls.find(call => call.data.text === "move home").data.thread_id;
    await send("Can you explain?");
    await visible(page.getByText("Mock CLI unavailable", {exact: true}));
    await page.getByRole("button", {name: "Retry chat reply"}).click();
    await visible(page.getByText("Reply to Can you explain?", {exact: true}));
    assert.equal(await page.locator(".user-message", {hasText: "Can you explain?"}).count(), 1);
    assert.deepEqual(calls.filter(call => call.data.text === "Can you explain?").map(call => !!call.data.chat_only), [false, true]);
    assert.equal(await page.locator("#position-check").count(), 1);

    await send("pump on");
    await visible(page.getByText("Arduino mock reports ON.", {exact: true}));
    await send("Wait here");
    await visible(page.locator(".pending-response"));
    await page.locator("#new-chat").click();
    await page.locator("#experiment-mode").selectOption("simulation");
    assert.equal(await page.locator("#position-check").count(), 0);
    await page.locator("#pump-off").click();
    await visible(page.locator(".response-text", {hasText: "Arduino mock reports OFF."}));
    const off = calls.find(call => call.data.text === "pump off");
    assert.notEqual(off.data.thread_id, moveThread);
    assert.equal(off.data.mode, "printer");
    assert.equal(off.data.pump_token, undefined);
    held.resolve();
    await page.locator(".history-item", {hasText: "Printer session"}).click();
    await visible(page.getByText("Reply to Wait here", {exact: true}));
    await visible(page.locator("#approve-position"));
    const remove = page.getByRole("button", {name: "Delete chat · Printer session"});
    page.once("dialog", dialog => dialog.dismiss());
    await remove.click();
    assert.equal(await page.locator("#position-check").count(), 1);
    page.once("dialog", dialog => dialog.accept());
    await remove.click();
    await visible(page.locator(".response-text", {hasText: "Arduino mock reports OFF."}));
    await page.reload();
    await visible(page.locator(".response-text", {hasText: "Arduino mock reports OFF."}));
    assert.equal(await page.locator(".history-item").count(), 1);
    assert.deepEqual(calls.filter(call => call.path.endsWith("delete-thread")).map(call => call.data.thread_id), [moveThread]);
    assert.ok(!calls.some(call => call.data.text === "approve move"));
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
});

test("cylinder loop binds each approval to its stage, chat and measured capture", async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const calls = [];
    await page.route("**/experiment/**", async route => {
      if (route.request().method() === "GET") return route.fulfill({json: {printer_available: true}});
      const data = route.request().postDataJSON();
      calls.push(data);
      let stage, summary;
      if (data.text === "run cylinder loop") return route.fulfill({json: {run_id: "mesh", phase: "awaiting",
        mesh_clear_required: true, messages: [{role: "Printer", text: "Bed mesh is active."}]}});
      if (["clear mesh and retry preview", "move to it"].includes(data.text)) [stage, summary] = ["approach", "Review the approach."];
      else if (data.text === "approve move" && data.run_id === "approach") [stage, summary] = ["pulse", "At the cylinder. Review the pulse."];
      else if (data.text === "approve loop pulse") [stage, summary] = ["home", "Pump OFF confirmed. Review home."];
      else if (data.text === "approve move" && data.run_id === "home") summary = "Arrived home.";
      else if (data.text === "cancel") return route.fulfill({json: {run_id: data.run_id, phase: "cancelled", messages:[{role:"Printer", text:"Run cancelled."}]}});
      else return route.fulfill({status: 400, json: {error: "Unexpected request"}});
      return route.fulfill({json: {
        run_id: stage || "home", phase: stage ? "awaiting" : "completed", loop_stage: stage,
        messages: [{role: "Printer", text: summary}]
      }});
    });
    await page.goto(process.env.LAB_TEST_URL || "http://localhost:8769");
    await page.waitForFunction(() => !document.querySelector('option[value="printer"]').disabled);
    await page.locator("#experiment-mode").selectOption("printer");
    // Stand in for local capture/geometry here. The control flow still uses
    // the real composer, stored turn and HTTP dispatcher.
    await page.evaluate(() => {
      runStereoAction = async (action, {threadId, attach}) => {
        if (action !== "detect object") throw new Error("Expected fresh detection");
        stereoCurrent = {id: "measured-pair", threadId, setupId: cameraSetupId, imageSize: [1920,1080],
          when: Date.now(), order: true, verified: true, cylinderPoint: 1, reference: {}, picks: [null, null], points: []};
        attach(stereoCurrent);
        return "Cylinder top X 76, Y 100, Z 65 mm.";
      };
    });
    await page.locator("#chat-input").fill("move to it");
    await page.locator("#chat-input").press("Enter");
    await page.getByText("Detect the cylinder in a fresh pair to measure its printer XYZ.").waitFor();
    assert.equal(calls.length, 0);
    await page.locator("#new-chat").click();
    const loopLabel = "Original-bed cylinder loop · Pump 1";
    await page.getByLabel("Travel speed (mm/s)").fill("13.25");
    await page.getByRole("button", {name: loopLabel}).click();
    const card = page.locator("#position-check");
    await card.getByRole("button", {name: "Clear mesh and retry preview"}).click();
    await card.getByText("Review approach to cylinder").waitFor();
    const approve = card.locator("#approve-position");
    await page.locator("#language-toggle").click();
    await card.getByText("Ստուգիր գլանին մոտենալու ուղին").waitFor();
    await page.locator("#language-toggle").click();
    await card.getByRole("checkbox").check();
    await page.locator("#new-chat").click();
    assert.equal(await card.count(), 0);
    await page.locator(".history-item", {hasText: loopLabel}).click();
    assert.ok(await approve.isDisabled());
    await card.getByRole("checkbox").check();
    await approve.click();
    await card.getByText("Review pump pulse").waitFor();
    assert.ok(await approve.isDisabled());
    const checkbox = card.getByRole("checkbox");
    await checkbox.check();
    await card.getByRole("button", {name: "Approve pulse"}).click();
    await card.getByText("Review return home").waitFor();
    assert.equal(await checkbox.count(), 0);
    await approve.click();
    await page.getByText("Arrived home.", {exact: true}).waitFor();
    assert.deepEqual(calls.map(c => [c.text,c.run_id,c.outlet_at_nozzle_tip,c.open_receiver_aligned]), [
      ["run cylinder loop",null,undefined,undefined], ["clear mesh and retry preview","mesh",undefined,undefined],
      ["approve move","approach",true,undefined],
      ["approve loop pulse","pulse",undefined,true], ["approve move","home",undefined,undefined]
    ]);
    assert.deepEqual(calls.filter(call => "travel_speed_mm_s" in call).map(call => [call.text, call.travel_speed_mm_s]),
      [["run cylinder loop", 13.25]]);
    assert.ok(calls.every(c => c.capture_id === "measured-pair" && c.setup_id && c.thread_id === calls[0].thread_id));
    await page.getByRole("button", {name:"Preview approach to cylinder"}).click();
    await card.getByText("Review approach to cylinder").waitFor();
    await page.reload();
    await card.getByText(/capture for this loop is no longer current/).waitFor();
    assert.ok(await approve.isDisabled());
    await card.getByRole("button", {name:"Cancel",exact:true}).click();
    await page.getByText("Run cancelled.", {exact:true}).waitFor();
    assert.deepEqual(calls.slice(-2).map(c => c.text), ["move to it","cancel"]);
  } finally { await browser.close(); }
});
