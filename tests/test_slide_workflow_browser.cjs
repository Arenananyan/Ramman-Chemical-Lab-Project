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
  const browser = await chromium.launch();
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

    const [capture] = await Promise.all([commandReply("finish capture"), quick("capture pair").click()]);
    const captureData = await capture.json();
    assert.ok(captureData.capture_id);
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

    await submit("Move over it.");
    await page.locator("#chat-log").getByText(/Which drop\?/i).last().waitFor();
    assert.equal(await page.locator("[data-drop-choice]:visible").count(), 3);
    assert.equal(requests.includes("preview raman head over glass"), false);
    const [clarified] = await Promise.all([commandReply("preview raman head over glass"),
      workspace.locator('.slide-marker[data-drop-id="' + blue.id + '"]').last().click()]);
    const clarifiedPlan = await clarified.json();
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
    assert.equal(plan.drop_id, blue.id);
    assert.deepEqual(plan.messages, clarifiedPlan.messages);
    assert.equal(requests.includes("approve move"), false);
    const approval = page.locator("#approve-position");
    const clearance = page.locator("#position-check input[type=checkbox]:visible, #chat-log input[type=checkbox]:visible").last();
    await clearance.waitFor();
    assert.ok(await approval.isDisabled());
    await clearance.check();
    const [approvalResponse] = await Promise.all([commandReply("approve move"), approval.click()]);
    const completed = await approvalResponse.json();
    assert.equal(completed.phase, "completed");
    assert.equal(approvalResponse.request().postDataJSON().clearance_confirmed, true);
    assert.equal(requests.some(cmd => /pump .*on|approve .*pulse/i.test(cmd)), false);
    assert.deepEqual(errors, []);
  } catch (error) {
    console.error("Requests", requests, "UI errors", errors, "Desk", (await page.locator("main").innerText()).slice(-3100));
    throw error;
  }
});
