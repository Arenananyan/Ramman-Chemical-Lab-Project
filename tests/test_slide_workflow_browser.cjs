// Override the bundled three-drop sample with LAB_SLIDE_PAIR. The local fixture owns
// the two replay cameras, printer simulator and pump simulator in this test.
const test = require("node:test");
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {createInterface} = require("node:readline");
const {existsSync} = require("node:fs");
const path = require("node:path");
let chromium;
try { ({chromium} = require("playwright")); } catch {}

const root = path.resolve(__dirname, "..");
const pair = process.env.LAB_SLIDE_PAIR;
const venv = path.join(root, ".venv/bin/python");
const python = process.env.LAB_TEST_PYTHON || (existsSync(venv) ? venv : "python3");

test("slide capture, matching, linked selection, clarification, coordinates and approved simulated approach", {
  skip: !chromium && "Install Playwright Chromium to run this test.",
  timeout: 120000
}, async t => {
  const source = pair ? ["--pair", path.resolve(pair)] : ["--slide"];
  const simulator = spawn(python, ["-u", "tests/serve_cylinder_dry_run.py", "--port", "0", ...source],
    {cwd: root, stdio: ["ignore", "pipe", "inherit"]});
  t.after(() => simulator.kill());
  const address = await new Promise((resolve, reject) => {
    const lines = createInterface({input: simulator.stdout});
    lines.on("line", line => {
      const match = line.match(/http:\/\/localhost:\d+\//);
      if (match) resolve(match[0]);
    });
    simulator.once("error", reject);
    simulator.once("exit", code => reject(new Error("Simulator exited with " + code)));
  });
  const browser = await chromium.launch({executablePath: process.env.LAB_CHROMIUM});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: {width: 1440, height: 960}, reducedMotion: "reduce"});
  page.setDefaultTimeout(10000);
  const requests = [], errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", req => {
    if (req.url().endsWith("/experiment/chat")) requests.push(req.postDataJSON().text);
  });
  const commandReply = text => page.waitForResponse(res =>
    res.url().endsWith("/experiment/chat") && res.request().postDataJSON().text === text);
  async function submit(text) {
    await page.locator("#chat-input").fill(text);
    await page.locator("#send").click();
  }
  const quick = action => page.locator('[data-slide-command="' + action + '"]');
  const workspace = page.locator("#slide-workspace");
  const captureApproval = page.locator("#position-check").getByRole("button", {name: "Approve and capture", exact: true});
  const travelSpeed = page.locator("#travel-speed");
  async function prepareCapture(trigger, expectedSpeed = 30) {
    const previous = requests.filter(text => text === "begin capture").length;
    const [response] = await Promise.all([commandReply("prepare capture pair"), trigger()]);
    const plan = await response.json();
    const request = response.request().postDataJSON();
    assert.equal(request.travel_speed_mm_s, expectedSpeed);
    assert.equal(plan.capture_pair_pending, true);
    assert.equal(plan.phase, "awaiting");
    assert.ok(plan.run_id);
    await captureApproval.waitFor();
    assert.ok(await travelSpeed.isDisabled());
    assert.ok((await page.locator("#position-check").textContent()).includes(expectedSpeed + " mm/s"));
    assert.equal(requests.filter(text => text === "begin capture").length, previous);
    return {run: plan.run_id, thread: request.thread_id, motion: plan.motion};
  }

  async function approveCapture(plan, size) {
    const start = requests.length;
    const [approval, begin, finish] = await Promise.all([
      commandReply("approve capture pair"), commandReply("begin capture"), commandReply("finish capture"),
      captureApproval.click()
    ]);
    assert.deepEqual(requests.slice(start).filter(text => ["approve capture pair", "begin capture", "finish capture"].includes(text)),
                     ["approve capture pair", "begin capture", "finish capture"]);
    assert.equal(approval.request().postDataJSON().travel_speed_mm_s, undefined);
    const ready = await approval.json();
    assert.equal(ready.capture_pair_ready, true);
    assert.equal(ready.phase, "capture_ready");
    for (const response of [approval, begin, finish]) {
      const body = response.request().postDataJSON();
      assert.equal(body.run_id, plan.run);
      assert.equal(body.thread_id, plan.thread);
    }
    const first = begin.request().postDataJSON(), last = finish.request().postDataJSON();
    assert.ok(first.capture_pair_run && last.capture_pair_run);
    assert.deepEqual(first.image_size, size);
    assert.equal(first.capture_id, last.capture_id);
    const captured = await finish.json();
    assert.equal(captured.capture_id, first.capture_id);
    assert.deepEqual(captured.capture_pose, [100, 222.94, 200]);
    assert.ok(!captured.pose_error, captured.pose_error);
    return captured;
  }

  async function selected(id) {
    await workspace.locator('tr[data-drop-id="' + id + '"].is-selected').waitFor();
    assert.equal(await workspace.locator('.slide-marker[data-drop-id="' + id + '"][aria-pressed="true"]').count(), 2);
    assert.equal(await workspace.locator('tr[data-drop-id="' + id + '"] button[aria-pressed="true"]').count(), 1);
  }
  try {
    await page.goto(address);
    await page.locator("#dry-capture-pose").waitFor(); // Only supplied by the mock equipment server.
    await page.waitForFunction(() => document.querySelector("#experiment-mode").value === "printer");
    await workspace.waitFor();
    await submit("Find all the drops on this slide.");
    await page.locator("#chat-log").getByText(/capture (?:a )?pair/i).last().waitFor();
    assert.equal(requests.includes("begin capture"), false);

    // The mock starts at the registered pose. Taking frames still requires consent.
    assert.equal(await travelSpeed.inputValue(), "30");
    await travelSpeed.fill("16.5");
    for (const [command, expected] of [
      ["preview 105 220 200", 16.5],
      ["Please preview the head to X105, Y220, Z200.", 16.5],
      ["preview 105 220 200 7", 7]
    ]) {
      const [response] = await Promise.all([commandReply(command), submit(command)]);
      assert.equal(response.request().postDataJSON().travel_speed_mm_s, 16.5);
      const result = await response.json();
      assert.ok(result.messages.some(message => message.text.includes("at " + expected + " mm/s")), JSON.stringify(result));
    }
    await travelSpeed.fill("30");
    const firstPlan = await prepareCapture(() => quick("capture pair").click());
    const [mapped, captureData] = await Promise.all([commandReply("map pump reach"),
      approveCapture(firstPlan, [1920, 1080])]);
    const firstMap = (await mapped.json()).pump_reach_map;
    const reachToggle = workspace.locator("#pump-reach-toggle");
    const reachChannel = workspace.locator("#pump-reach-channel");
    const polygons = workspace.locator(".slide-view .pump-reach-polygon");
    async function verifyReach(map, shift) {
      const [[left, right], [bottom, top]] = ["x", "y"].map((axis, i) => {
        const [lo, hi] = map.toolhead_bounds_mm[axis], [bedLo, bedHi] = map.bed_bounds_mm[axis];
        return [Math.max(bedLo, lo + shift[i]), Math.min(bedHi, hi + shift[i])];
      });
      const corners = [[left, bottom], [right, bottom], [right, top], [left, top]];
      await polygons.nth(1).waitFor();
      const views = await polygons.evaluateAll(items => items.map(poly => ({
        box: poly.ownerSVGElement.getAttribute("viewBox").trim().split(/[ ,]+/).map(Number),
        points: Array.from(poly.points, point => [point.x, point.y])
      })));
      assert.equal(views.length, 2);
      for (const [index, view] of views.entries()) {
        assert.deepEqual(view.box, [0, 0, 1920, 1080]);
        assert.equal(view.points.length, 4);
        const matrix = map.bed_to_image[index];
        for (const [x, y] of corners) {
          const [u, v, w] = matrix.map(([a, b, c]) => a * x + b * y + c);
          assert.ok(view.points.some(([px, py]) => Math.hypot(px - u/w, py - v/w) <= 1),
                    "The projected bed corner should align with the outlet reach in camera " + (index + 1));
        }
      }
      return views.map(view => view.points);
    }
    // Registration can show an outlet's limits before the operator detects the slide.
    await reachToggle.check();
    await reachChannel.selectOption("1");
    const firstOutlet = await verifyReach(firstMap, [-43, -11]);
    await reachChannel.selectOption("4");
    const fourthOutlet = await verifyReach(firstMap, [-43, -31]);
    fourthOutlet.forEach((points, i) => assert.notDeepEqual(points, firstOutlet[i]));
    if (process.env.LAB_REACH_SCREENSHOT) await workspace.screenshot({path: process.env.LAB_REACH_SCREENSHOT});
    await reachToggle.uncheck();
    await polygons.first().waitFor({state: "hidden"});
    await workspace.locator("img.slide-image").first().waitFor();
    await quick("detect glass").click();
    await workspace.locator(".slide-contour polygon.line").first().waitFor();
    assert.equal(await workspace.locator(".slide-contour polygon.line").count(), 2);

    async function detect(action) {
      const [reply] = await Promise.all([commandReply("analyze drops frames"), action()]);
      const result = await reply.json();
      assert.equal(result.capture_id, captureData.capture_id);
      assert.deepEqual(result.drops.map(d => d.color).sort(), ["blue", "clear", "yellow"]);
      assert.ok(result.drops.every(d => d.status === "matched"));
      assert.ok(result.glass_target_available && result.preview_remaining_seconds > 0);
      await workspace.locator("tr[data-drop-id]").nth(2).waitFor();
      assert.equal(await workspace.locator(".slide-marker").count(), 6);
      return result;
    }
    const buttons = await detect(() => quick("detect drops").click());
    const words = await detect(() => submit("Find all the drops on this slide."));
    assert.deepEqual(buttons.drops, words.drops);
    const blue = words.drops.find(d => d.color === "blue");
    const yellow = words.drops.find(d => d.color === "yellow");
    assert.equal(await workspace.locator("tr.is-selected").count(), 0);

    await travelSpeed.fill("17.5");
    await submit("Move over it.");
    await page.locator("#chat-log").getByText(/Which drop\?/i).last().waitFor();
    assert.equal(await page.locator("[data-drop-choice]:visible").count(), 3);
    assert.equal(requests.includes("preview raman head over glass"), false);
    const [clarified] = await Promise.all([commandReply("preview raman head over glass"),
      workspace.locator('.slide-marker[data-drop-id="' + blue.id + '"]').last().click()]);
    const clarifiedPlan = await clarified.json();
    assert.equal(clarified.request().postDataJSON().travel_speed_mm_s, 17.5);
    assert.match(clarifiedPlan.motion, /at 17\.5 mm\/s/);
    assert.equal(clarifiedPlan.drop_id, blue.id);
    await selected(blue.id);
    const [cancelled] = await Promise.all([commandReply("cancel"),
      page.locator("#position-check").getByRole("button", {name: "Cancel", exact: true}).click()]);
    assert.ok(cancelled.ok());
    await workspace.locator('tr[data-drop-id="' + yellow.id + '"] button').click();
    await selected(yellow.id);
    await workspace.locator('tr[data-drop-id="' + blue.id + '"] button').click();
    await selected(blue.id);

    await workspace.locator('.slide-marker[data-drop-id="' + yellow.id + '"]').first().click();
    await selected(yellow.id);
    await submit("Where should the Raman head go for the blue drop?");
    await selected(blue.id);
    const messages = page.locator("#chat-log");
    const expected = blue.raman_xy_mm.map(value => value.toFixed(2));
    const coordinatesLine = messages.getByText(new RegExp("Raman.*" + expected[0].replace(".", "\\.") + ".*" + expected[1].replace(".", "\\."), "i"));
    await coordinatesLine.last().waitFor();
    await quick("show raman coordinates").click();
    await coordinatesLine.nth(1).waitFor();
    assert.equal(await coordinatesLine.nth(1).innerText(), await coordinatesLine.first().innerText());
    assert.equal(requests.filter(cmd => cmd === "preview raman head over glass").length, 1);
    assert.equal(requests.includes("approve move"), false);

    await page.locator("#language-toggle").click();
    await workspace.getByRole("table", {name: /Կաթիլների/}).waitFor();
    assert.equal(await workspace.locator(".slide-marker").count(), 6);
    await page.locator("#language-toggle").click();
    await workspace.getByRole("table", {name: /Drop measurements/i}).waitFor();
    const [preview] = await Promise.all([commandReply("preview raman head over glass"), quick("preview approach").click()]);
    const plan = await preview.json();
    assert.equal(plan.phase, "awaiting");
    assert.equal(preview.request().postDataJSON().travel_speed_mm_s, 17.5);
    assert.equal(plan.drop_id, blue.id);
    assert.deepEqual(plan.messages, clarifiedPlan.messages);
    assert.equal(requests.includes("approve move"), false);
    const approval = page.locator("#approve-position");
    const clearance = page.locator("#position-check input[type=checkbox]:visible, #chat-log input[type=checkbox]:visible").last();
    await clearance.waitFor();
    assert.ok(await approval.isDisabled());
    await clearance.check();
    await travelSpeed.fill("30");
    const [approvalResponse] = await Promise.all([commandReply("approve move"), approval.click()]);
    const completed = await approvalResponse.json();
    assert.equal(completed.phase, "completed");
    assert.equal(approvalResponse.request().postDataJSON().travel_speed_mm_s, undefined);
    assert.equal(approvalResponse.request().postDataJSON().clearance_confirmed, true);
    // The approved approach moved the virtual printer away. Cancel a typed capture request,
    // then request a calibrated pair from Camera setup and verify the return before imaging.
    const abandoned = await prepareCapture(() => submit("capture pair"));
    const [cancelResponse] = await Promise.all([commandReply("cancel"),
      page.locator("#position-check").getByRole("button", {name: "Cancel", exact: true}).click()]);
    assert.equal((await cancelResponse.json()).phase, "cancelled");
    await captureApproval.waitFor({state: "hidden"});
    assert.equal(requests.filter(text => text === "begin capture").length, 1);
    await submit("camera");
    await page.locator("#camera-resolution").selectOption("calibrated");
    await travelSpeed.fill("42.5");
    const secondPlan = await prepareCapture(() => page.locator("#capture").click(), 42.5);
    const legSpeeds = Array.from(secondPlan.motion.matchAll(/at ([\d.]+) mm\/s/g), match => Number(match[1]));
    assert.deepEqual(legSpeeds, [30, 42.5, 30]);
    assert.notEqual(secondPlan.run, abandoned.run);
    const secondCapture = await approveCapture(secondPlan, [1024, 576]);
    assert.notEqual(secondCapture.capture_id, captureData.capture_id);
    await page.waitForFunction(() => !document.getElementById("travel-speed").disabled);
    await page.reload();
    await travelSpeed.waitFor();
    assert.equal(await travelSpeed.inputValue(), "42.5");
    const profile = {"1": [-43, -11], "2": [-43, -17], "3": [-43, -24], "4": [-43, -31]};
    // A shift saved by an older version of the desk is available when explicitly requested.
    await page.evaluate(() => localStorage.setItem("ramman.glassPumpShift.v1.2.[-43,-17]", "[6,7]"));
    const channel = workspace.locator("#glass-pump-channel");
    const shiftX = workspace.locator("#glass-pump-shift-x");
    const shiftY = workspace.locator("#glass-pump-shift-y");
    const shift = async () => [Number(await shiftX.inputValue()), Number(await shiftY.inputValue())];
    const pumpPreview = workspace.getByRole("button", {name: "Move pump to glass", exact: true});
    const pumpClearance = workspace.locator("#glass-pump-clearance");
    async function locateGlass() {
      const plan = await prepareCapture(() => quick("capture pair").click(), 42.5);
      const pair = await approveCapture(plan, [1920, 1080]);
      const [detected] = await Promise.all([commandReply("analyze glass frames"), quick("detect glass").click()]);
      const glass = await detected.json();
      assert.equal(glass.capture_id, pair.capture_id);
      assert.ok(glass.pump_glass_target_available);
      assert.deepEqual(glass.pump_head_offsets_xy_mm, profile);
      return glass;
    }
    async function previewPump(glass, offset, {custom = false, outlet = 2, z = null} = {}) {
      assert.ok(await pumpPreview.isDisabled());
      await pumpClearance.check();
      const approvalsBefore = requests.filter(command => command === "approve move").length;
      const [response] = await Promise.all([commandReply("preview pump head over glass"), pumpPreview.click()]);
      const parameters = response.request().postDataJSON();
      assert.equal(parameters.capture_id, glass.capture_id);
      assert.equal(parameters.detection_revision, glass.detection_revision);
      assert.equal(parameters.pump_channel, outlet);
      assert.equal(parameters.travel_speed_mm_s, 42.5);
      assert.equal(parameters.working_z_mm, z);
      assert.equal(parameters.clearance_confirmed, true);
      assert.deepEqual(parameters.pump_tip_offset_xy_mm, custom ? offset : undefined);
      const plan = await response.json();
      assert.equal(plan.phase, "awaiting");
      assert.equal(plan.glass_pump_channel, outlet);
      assert.match(plan.motion, /at 42\.5 mm\/s/);
      const [x, y] = glass.bed_xy_mm.map((v, i) => (v - offset[i]).toFixed(3));
      const position = "X " + x + ", Y " + y + ", Z " + (z ?? 200).toFixed(3);
      assert.ok(plan.motion.includes(position), plan.motion);
      assert.equal(requests.filter(command => command === "approve move").length, approvalsBefore);
      return {id: plan.run_id, position};
    }
    async function approvePump(plan) {
      const approve = page.locator("#approve-position");
      const [response] = await Promise.all([commandReply("approve move"), approve.click()]);
      assert.equal(response.request().postDataJSON().run_id, plan.id);
      assert.equal(response.request().postDataJSON().travel_speed_mm_s, undefined);
      const positioned = await response.json();
      assert.equal(positioned.phase, "completed");
      assert.ok(positioned.messages.some(message => message.text.includes(plan.position)));
      await page.waitForFunction(() => !document.getElementById("send").disabled);
    }
    const glass = await locateGlass();
    const contourViews = () => workspace.locator(".slide-contour").evaluateAll(items =>
      items.map(item => item.getAttribute("viewBox")));
    const slideZoom = await contourViews();
    assert.equal(slideZoom.length, 2);
    assert.ok(slideZoom.every(box => Number(box.split(/[ ,]+/)[2]) < 1920));
    for (const [pump, expectedShift] of Object.entries(profile)) {
      await channel.selectOption(pump);
      assert.deepEqual(await shift(), expectedShift);
    }
    await channel.selectOption("2");
    await reachToggle.check();
    assert.equal(await reachChannel.inputValue(), "2");
    const defaultReach = await verifyReach(glass.pump_reach_map, profile["2"]);
    await workspace.locator("#glass-pump-use-saved").click();
    assert.deepEqual(await shift(), [6, 7]);
    await shiftX.fill("12");
    await shiftY.fill("-4");
    await channel.selectOption("3");
    assert.deepEqual(await shift(), profile["3"]);
    await channel.selectOption("2");
    assert.deepEqual(await shift(), [12, -4]);
    const customReach = await verifyReach(glass.pump_reach_map, [12, -4]);
    customReach.forEach((points, i) => assert.notDeepEqual(points, defaultReach[i]));
    await reachToggle.uncheck();
    await polygons.first().waitFor({state: "hidden"});
    assert.deepEqual(await contourViews(), slideZoom);
    const customPlan = await previewPump(glass, [12, -4], {custom: true});
    const [statusResponse] = await Promise.all([commandReply("status"), submit("status")]);
    const pending = await statusResponse.json();
    assert.equal(pending.phase, "awaiting");
    assert.equal(pending.run_id, customPlan.id);
    assert.equal(pending.capture_id, glass.capture_id);
    assert.equal(pending.detection_revision, glass.detection_revision);
    assert.equal(pending.glass_pump_channel, 2);
    await approvePump(customPlan);

    const secondGlass = await locateGlass();
    await channel.selectOption("2");
    assert.deepEqual(await shift(), profile["2"]);
    const measuredPlan = await previewPump(secondGlass, profile["2"]);
    await approvePump(measuredPlan);
    // Simulate a saved capture from before outlet calibrations were included in the metadata.
    await page.evaluate(captureId => {
      const key = "ramman.chat.v2." + sessionStorage.getItem("ramman.active.v2");
      const thread = JSON.parse(localStorage.getItem(key));
      const meta = thread.turns.find(turn => turn.capture?.id === captureId).capture;
      delete meta.pumpHeadOffsetsXY;
      delete meta.pumpReachMap;
      delete meta.pumpGlassTargetAvailable;
      delete meta.detectionRevision;
      localStorage.setItem(key, JSON.stringify(thread));
    }, secondGlass.capture_id);
    const [configuration] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith("/experiment/status")), page.reload()
    ]);
    assert.deepEqual((await configuration.json()).pump_head_offsets_xy_mm, profile);
    await channel.selectOption("2");
    assert.deepEqual(await shift(), profile["2"]);
    await pumpClearance.check();
    assert.ok(await pumpPreview.isDisabled());
    // Reproduce an older saved view with a verified pump 1 Z but no current motion target.
    const refresh = workspace.locator("#glass-pump-refresh");
    const workingZ = workspace.locator("#glass-pump-z");
    await channel.selectOption("1");
    assert.deepEqual(await shift(), profile["1"]);
    await workingZ.fill("10");
    await pumpClearance.check();
    assert.ok(await pumpPreview.isDisabled());
    const cancelledAt = requests.length;
    await prepareCapture(() => refresh.click(), 42.5);
    const [cancelledRefresh] = await Promise.all([commandReply("cancel"),
      page.locator("#position-check").getByRole("button", {name: "Cancel", exact: true}).click()]);
    assert.equal((await cancelledRefresh.json()).phase, "cancelled");
    await captureApproval.waitFor({state: "hidden"});
    assert.deepEqual(requests.slice(cancelledAt), ["prepare capture pair", "cancel"]);
    const [stationary] = await Promise.all([commandReply("status"), submit("status")]);
    assert.ok((await stationary.json()).messages.some(message => message.text.includes(measuredPlan.position)));
    assert.equal(await workingZ.inputValue(), "10");

    // Keep an explicit offset draft across refresh; the clearance check must be done again.
    const recoveryShift = [-42.5, -10.75];
    await shiftX.fill(String(recoveryShift[0]));
    await shiftY.fill(String(recoveryShift[1]));
    await pumpClearance.check();
    const recoveryStart = requests.length;
    const moveLauncher = page.locator("#slide-move-pump");
    assert.equal(await moveLauncher.innerText(), "Move pump to glass");
    const refreshPlan = await prepareCapture(() => moveLauncher.click(), 42.5);
    const [analysis, freshCapture] = await Promise.all([
      commandReply("analyze glass frames"), approveCapture(refreshPlan, [1920, 1080])
    ]);
    const recovered = await analysis.json();
    assert.notEqual(freshCapture.capture_id, secondGlass.capture_id);
    assert.equal(analysis.request().postDataJSON().capture_id, freshCapture.capture_id);
    assert.equal(analysis.request().postDataJSON().thread_id, refreshPlan.thread);
    assert.equal(recovered.capture_id, freshCapture.capture_id);
    assert.ok(recovered.pump_glass_target_available);
    assert.deepEqual(requests.slice(recoveryStart).filter(text => text !== "map pump reach" && text !== "invalidate camera setup"),
                     ["prepare capture pair", "approve capture pair", "begin capture", "finish capture", "analyze glass frames"]);
    await page.waitForFunction(() => !document.getElementById("send").disabled);
    assert.equal(await channel.inputValue(), "1");
    assert.deepEqual(await shift(), recoveryShift);
    assert.equal(await workingZ.inputValue(), "10");
    assert.ok(!await pumpClearance.isChecked());
    await approvePump(await previewPump(recovered, recoveryShift, {custom: true, outlet: 1, z: 10}));
    assert.equal(requests.some(cmd => /^(?:approve )?pump(?: |$)/i.test(cmd)), false);
    assert.deepEqual(errors, []);
  } catch (error) {
    console.error("Requests", requests, "UI errors", errors, "Desk", (await page.locator("main").innerText()).slice(-3100));
    throw error;
  }
});
