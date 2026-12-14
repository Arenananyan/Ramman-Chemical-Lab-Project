// Exercise the real desk controls with an intercepted Arduino response for every request.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright");

test("pump selector, pulse approval and manual lease keep their channel", async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const base = "http://localhost:19897";
    const web = path.join(__dirname, "..", "webcams");
    const commands = [];
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route(base + "/**", async route => {
      const url = new URL(route.request().url());
      if (url.pathname === "/experiment/connections") return route.fulfill({json: {printer:"connected", pump_usb_present:true}});
      if (url.pathname === "/experiment/status") return route.fulfill({json: {printer_available: true}});
      if (url.pathname === "/experiment/pump-keepalive") return route.fulfill({json: {active: true}});
      if (url.pathname !== "/experiment/chat") {
        return route.fulfill({path: path.join(web, url.pathname === "/" ? "index.html" : url.pathname)});
      }
      const request = route.request().postDataJSON();
      commands.push(request);
      const reply = {run_id: null, phase: "idle", messages: [{role: "Pump", text: "Confirmed " + request.text}]};
      if (request.text === "pump 2 pulse 1.5") Object.assign(reply, {
        run_id: "second-pump", phase: "awaiting", pump_channel: 2, pulse_seconds: 1.5
      });
      if (request.text === "approve pump 2 pulse") Object.assign(reply, {run_id: "second-pump", phase: "completed"});
      const manual = /^pump ([1-4]) on$/.exec(request.text);
      if (manual) Object.assign(reply, {pump_token: "manual-" + manual[1], manual_channel: Number(manual[1])});
      if (request.text === "pump 4 pulse 1.5") Object.assign(reply, {
        run_id: "fourth-pump", phase: "awaiting", pump_channel: 4, pulse_seconds: 1.5
      });
      if (request.text === "approve pump 4 pulse") Object.assign(reply, {run_id: "fourth-pump", phase: "completed"});
      return route.fulfill({json: reply});
    });
    await page.goto(base);
    await page.waitForFunction(() => !document.querySelector('option[value="printer"]').disabled);
    await page.locator("#experiment-mode").selectOption("printer");
    await page.getByText("Pump controls", {exact: true}).click();
    await page.getByText("Fixed-power controls", {exact: true}).click();
    await page.locator("#pump-channel").selectOption("2");
    await page.locator("#manual-pulse-seconds").fill("1.5");
    await page.getByRole("button", {name: "Preview pulse"}).click();
    const approve = page.getByRole("button", {name: "Approve pump 2 pulse", exact: true});
    await approve.waitFor();
    assert.deepEqual(commands.map(entry => entry.text), ["pump 2 pulse 1.5"]);
    await page.locator("#pump-channel").selectOption("1");
    await approve.click();
    await page.getByText("Confirmed approve pump 2 pulse", {exact: true}).waitFor();
    assert.equal(commands[1].run_id, "second-pump");
    await page.locator("#pump-channel").selectOption("2");
    await page.locator("#manual-pump-on").click();
    await page.getByText("Pump 2 · D10 is on", {exact: true}).waitFor();
    await page.locator("#pump-channel").selectOption("1");
    await page.locator("#manual-pump-off").click();
    await page.getByText("Confirmed pump 1 off", {exact: true}).waitFor();
    assert.equal(await page.locator("#pump-status").textContent(), "Pump 2 · D10 is on");
    await page.getByRole("button", {name: "All pumps off", exact: true}).click();
    await page.locator("#pump-status").getByText("Confirmed pump off", {exact: true}).waitFor();
    assert.deepEqual(commands.map(entry => entry.text),
      ["pump 2 pulse 1.5", "approve pump 2 pulse", "pump 2 on", "pump 1 off", "pump off"]);
    for (const channel of ["3", "4"]) {
      await page.locator("#pump-channel").selectOption(channel);
      assert.equal(await page.locator("#pwm-run-form").isHidden(), true);
      assert.equal(await page.locator("#pwm-preview").isDisabled(), true);
      assert.equal(await page.locator("#manual-pump-off").isVisible(), true);
      assert.equal(await page.locator("#manual-pulse-preview").isVisible(), true);
    }
    await page.locator("#manual-pulse-preview").click();
    const fourth = page.getByRole("button", {name: "Approve pump 4 pulse", exact: true});
    await fourth.waitFor();
    assert.match(await page.locator("#position-check h3").textContent(), /Pump 4/);
    await page.locator("#pump-channel").selectOption("3");
    await fourth.click();
    await page.getByText("Confirmed approve pump 4 pulse", {exact: true}).waitFor();
    assert.equal(commands.at(-1).run_id, "fourth-pump");
    await page.locator("#manual-pump-off").click();
    await page.locator("#pump-status").getByText("Confirmed pump 3 off", {exact: true}).waitFor();
    await page.locator("#manual-pump-on").click();
    await page.locator("#pump-status").getByText("Pump 3 · D11 is on", {exact: true}).waitFor();
    await page.getByRole("button", {name: "All pumps off", exact: true}).click();
    await page.locator("#pump-status").getByText("Confirmed pump off", {exact: true}).waitFor();
    assert.deepEqual(commands.slice(-5).map(entry => entry.text),
      ["pump 4 pulse 1.5", "approve pump 4 pulse", "pump 3 off", "pump 3 on", "pump off"]);
    await page.locator("#pump-channel").selectOption("1");
    assert.equal(await page.locator("#pwm-run-form").isVisible(), true);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
});
