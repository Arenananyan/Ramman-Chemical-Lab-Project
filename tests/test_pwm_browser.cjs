// Drives the real desk and command router against the in-memory timed PWM Arduino.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {createInterface} = require("node:readline");
const path = require("node:path");
const {chromium} = require("playwright");

test("PWM form previews, approves, observes and interrupts timed runs", {timeout:35000}, async t => {
  const root = path.resolve(__dirname, "..");
  const server = spawn(process.env.LAB_TEST_PYTHON || path.join(root, ".venv/bin/python"),
    ["-u", "tests/serve_cylinder_dry_run.py", "--port", "0", "--pwm"], {cwd:root, stdio:["ignore", "pipe", "inherit"]});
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
  const browser = await chromium.launch();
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
  const preview = page.locator("#pwm-preview");
  await preview.waitFor();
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
  await page.locator("#pwm-seconds").fill("0.625");
  const plan = await act("pump 2 run -43 0.625", () => preview.click());
  assert.deepEqual([plan.phase, plan.pump_channel, plan.power_percent, plan.pulse_seconds], ["awaiting", 2, -43, .625]);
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
  assert.deepEqual(errors, []);
});
