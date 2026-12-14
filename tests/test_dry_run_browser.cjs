// The browser loads the real operator UI with synthetic cameras and an intercepted equipment API.
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
let chromium;
try { ({chromium} = require("playwright")); } catch {}

const cases = [
  {name: "dry run with a matched top mark", marked: true},
  {name: "dry run with an outline estimate"},
  {name: "approve a pump 1 pulse after reloading at target", marked: true, pump: "pulse", channel: 1},
  {name: "approve a pump 2 pulse after reloading at target", marked: true, pump: "pulse", channel: 2},
  {name: "recover a lost pump 2 approach reply and return when the pulse has expired", pump: "return", channel: 2}
];
for (const {name, marked = false, pump, channel} of cases) test(name, {
  skip: !chromium && "Install Playwright Chromium to run this test."
}, async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const calls = [], errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.addInitScript(() => {
      const cameras = ["left", "right"].map(deviceId => ({deviceId, label: deviceId, kind: "videoinput"}));
      Object.defineProperty(navigator, "mediaDevices", {value: Object.assign(new EventTarget(), {
        enumerateDevices: async () => cameras, getUserMedia: async ({video}) => {
          const frame = document.createElement("canvas");
          frame.width = video?.width?.exact || 160;
          frame.height = video?.height?.exact || 90;
          const ctx = frame.getContext("2d");
          ctx.fillStyle = video?.deviceId?.exact === "left" ? "navy" : "red";
          const paint = () => ctx.fillRect(0, 0, frame.width, frame.height);
          paint();
          const stream = frame.captureStream(20);
          const timer = setInterval(() => stream.active ? paint() : clearInterval(timer), 50);
          return stream;
        }
      })});
    });
    const base = "http://localhost:28765";
    const web = path.join(__dirname, "..", "webcams");
    const awaiting = (stage, fields = {}) => ({run_id: stage, dry_stage: stage, phase: "awaiting", pump_enabled: Boolean(pump),
      messages: [{role: "Printer", text: stage}], ...fields});
    const apex = marked ? {height_above_paper_mm: 83.13, pixels: [[934, 525], [770, 515]]} : undefined;
    const measured = {cap_xy: [131.92, 97.55], cap_height_above_paper_mm: 82.07, apex_mark: apex};
    const signedPower = channel === 2 ? -42 : 100;
    const parked = awaiting("at_target", {...measured, target_z: 90, pulse_seconds: 0.5, cylinder_power_percent: signedPower,
      cylinder_pump_channel: channel, pulse_unavailable: pump === "return"});
    const done = {phase: "completed", run_id: "done", messages: [{role: "Printer", text: "Returned home."}]};
    await page.route(base + "/**", async route => {
      const url = new URL(route.request().url());
      if (url.pathname === "/experiment/connections") return route.fulfill({json: {printer:"connected", pump_usb_present:true}});
      if (url.pathname === "/experiment/status") return route.fulfill({json: {printer_available: true}});
      if (url.pathname === "/camera-exposure") return route.fulfill({json: {ok: true}});
      if (url.pathname !== "/experiment/chat") {
        return route.fulfill({path: path.join(web, url.pathname === "/" ? "index.html" : url.pathname)});
      }
      const data = route.request().postDataJSON();
      calls.push(data);
      let result;
      switch (data.text) {
        case "start cylinder dry run":
        case "start cylinder pump run":
          result = awaiting("prepare", {motion: "Lift vertically, then move to the registered camera position."}); break;
        case "approve dry preparation": result = awaiting("capture"); break;
        case "begin capture": result = {capture_id: data.capture_id}; break;
        case "finish capture": result = {capture_pose: [100, 222.94, 200]}; break;
        case "detect dry cylinder":
          result = awaiting("target", {...measured, marks: [[920, 530], [785, 521]],
            image_caps: [{cx: .48, cy: .49, width: .08, height: .12}, {cx: .41, cy: .48, width: .08, height: .11}],
            z_min_exclusive: 84, z_max_exclusive: 205}); break;
        case "preview dry run":
          result = awaiting("review", {...measured, target_z: data.target_z, pulse_seconds: data.pulse_seconds,
            cylinder_pump_channel: data.cylinder_pump_channel, cylinder_power_percent: data.cylinder_power_percent,
            motion: "Lift to Z 205 → cap → Z 90 → lift to Z 205 → home."}); break;
        case "approve dry run":
          if (pump === "return") return route.abort();
          result = pump ? parked : done; break;
        case "cylinder run status": result = parked; break;
        case "approve cylinder pulse":
        case "return without pulse": result = done; break;
        default: return route.fulfill({status: 400, json: {error: "Unexpected equipment action"}});
      }
      return route.fulfill({json: result});
    });
    await page.goto(base);
    await page.waitForFunction(() => !document.querySelector('option[value="printer"]').disabled);
    await page.locator("#experiment-mode").selectOption("printer");
    const travelSpeed = page.getByLabel("Travel speed (mm/s)", {exact: true});
    await travelSpeed.fill("18");
    await page.getByRole("button", {name: pump ? "Cylinder run · pump pulse" : "Cylinder dry run · pump off", exact: true}).click();
    const card = page.locator("#position-check");
    const prep = card.getByRole("button", {name: "Move to camera position"});
    assert.ok(await prep.isDisabled());
    await card.getByRole("checkbox").check();
    await prep.click();
    const z = card.getByRole("spinbutton", {name: "Absolute printer Z (mm)"});
    await z.waitFor();
    assert.equal(await z.inputValue(), "");
    const heightText = marked ? "Marked top above the paper · 83.1 mm" : "Estimated dome height above the paper · 82.1 mm";
    assert.equal(await card.locator(".dry-height").innerText(), heightText);
    assert.equal((await card.innerText()).includes("black dot could not be matched"), !marked);
    assert.match(await card.innerText(), /The printer measures Z from its own zero/);
    assert.equal(await page.locator(".stereo-photo > span:visible").count(), 2);
    assert.equal(await page.locator(".cap-outline:visible").count(), 2);
    assert.equal(await page.locator(".apex-cross:visible").count(), marked ? 2 : 0);
    if (marked) {
      const positions = await page.locator(".apex-cross").evaluateAll(nodes => nodes.map(n =>
        [parseFloat(n.style.left) * 19.2 - .5, parseFloat(n.style.top) * 10.8 - .5].map(Math.round)));
      assert.deepEqual(positions, apex.pixels);
    }
    await page.locator("#language-toggle").click();
    assert.match(await card.locator(".dry-height").innerText(), marked ? /Նշված գագաթի/ : /գնահատված բարձրությունը/);
    await page.locator("#language-toggle").click();
    const preview = card.getByRole("button", {name: pump ? "Preview approach and pulse" : "Preview dry run"});
    for (const invalid of ["", "84", "205", "90.1234"]) {
      await z.fill(invalid);
      assert.ok(await preview.isDisabled());
    }
    await z.fill("90");
    const cylinderPump = card.getByRole("combobox", {name: "Cylinder pump"});
    const selectedLabel = channel === 2 ? "Pump 2" : "Pump 1";
    if (pump) {
      assert.equal(await cylinderPump.inputValue(), "1");
      await cylinderPump.selectOption({label: selectedLabel});
      if (channel === 2) {
        await card.getByLabel("Direction", {exact:true}).selectOption({label:"Reverse"});
        await card.getByLabel("Power (%)", {exact:true}).fill("42");
      }
      const duration = card.getByRole("spinbutton", {name: /Pump pulse duration/});
      assert.equal(await duration.inputValue(), "");
      for (const invalid of ["", "0.09", "2.001"]) {
        await duration.fill(invalid);
        assert.ok(await preview.isDisabled());
      }
      await duration.fill("0.5");
    } else assert.equal(await cylinderPump.count(), 0);
    await travelSpeed.fill("11.5");
    await preview.click();
    const approve = card.getByRole("button", {name: pump ? "Move to target with pump off" : "Run with pump off"});
    assert.ok(await approve.isDisabled());
    assert.equal(await card.locator(".dry-height").innerText(), heightText);
    if (pump) assert.ok((await card.innerText()).includes(selectedLabel));
    assert.deepEqual(await card.locator(".dry-path li").allTextContents(),
      ["Lift to Z 205", "cap", "Z 90", "lift to Z 205", "home."]);
    await card.getByRole("checkbox").check();
    await travelSpeed.fill("4");
    await approve.click();
    if (pump) {
      if (pump === "return") {
        await page.getByRole("button", {name: "Check cylinder run status"}).waitFor();
      } else {
        await card.getByRole("button", {name: "Return without pulse"}).waitFor();
      }
      await page.reload();
      const retreat = card.getByRole("button", {name: "Return without pulse"});
      await retreat.waitFor();
      assert.equal(await card.getByRole("button", {name: "Cancel", exact: true}).count(), 0);
      assert.ok((await card.innerText()).includes(selectedLabel));
      assert.match(await card.innerText(), /Z 90 mm/);
      assert.match(await card.innerText(), /0\.5 s/);
      assert.ok((await card.innerText()).includes(channel === 2 ? "Reverse 42%" : "Forward 100%"));
      const pulse = card.getByRole("button", {name: "Pulse once and return home"});
      if (pump === "return") {
        assert.equal(await pulse.count(), 0);
        await retreat.click();
      } else {
        assert.ok(await pulse.isDisabled());
        assert.equal(calls.filter(c => c.text === "approve cylinder pulse").length, 0);
        await card.getByRole("checkbox", {name: /open receiver or catch cup/}).check();
        await pulse.click();
      }
    }
    await page.getByText("Returned home.", {exact: true}).waitFor();
    assert.equal(await card.count(), 0);
    assert.equal(await page.locator(".apex-cross:visible").count(), marked ? 2 : 0);
    const expected = [pump ? "start cylinder pump run" : "start cylinder dry run", "approve dry preparation", "begin capture",
      "finish capture", "detect dry cylinder", "preview dry run", "approve dry run"];
    if (pump) expected.push("cylinder run status", pump === "return" ? "return without pulse" : "approve cylinder pulse");
    assert.deepEqual(calls.map(c => c.text), expected);
    assert.deepEqual(calls.filter(call => "travel_speed_mm_s" in call).map(call => [call.text, call.travel_speed_mm_s]),
      [[expected[0], 18], ["preview dry run", 11.5]]);
    const [, prepare, begin, finish, detect, reviewed, approved] = calls;
    assert.equal(prepare.clearance_confirmed, true);
    assert.equal(begin.registration, "replacement-bed");
    assert.equal(new Set(begin.camera_ids).size, 2);
    assert.deepEqual(begin.image_size, [1920,1080]);
    assert.equal(detect.frames.length, 2);
    for (const encoded of detect.frames) {
      const png = Buffer.from(encoded, "base64");
      assert.equal(png.toString("ascii", 1, 4), "PNG");
      assert.equal(png.readUInt32BE(16), 1920);
      assert.equal(png.readUInt32BE(20), 1080);
    }
    assert.notEqual(detect.frames[0], detect.frames[1]);
    for (const req of [finish, detect, reviewed, approved]) {
      assert.equal(req.capture_id, begin.capture_id);
      assert.equal(req.setup_id, begin.setup_id);
    }
    assert.deepEqual([begin, finish, detect, reviewed, approved].map(req => req.run_id),
      ["capture", "capture", "capture", "target", "review"]);
    assert.equal(reviewed.target_z, 90);
    assert.equal(approved.target_z, 90);
    assert.equal(approved.clearance_confirmed, true);
    assert.equal(reviewed.cylinder_pump_channel, channel);
    assert.equal(approved.cylinder_pump_channel, channel);
    if (pump) {
      assert.equal(reviewed.pulse_seconds, 0.5);
      assert.equal(reviewed.cylinder_power_percent, signedPower);
      assert.equal(approved.cylinder_power_percent, signedPower);
      assert.equal(approved.pulse_seconds, 0.5);
      assert.equal(approved.receiver_confirmed, undefined);
      assert.equal(calls.at(-1).run_id, "at_target");
      if (pump === "pulse") {
        assert.equal(calls.at(-1).cylinder_pump_channel, channel);
        assert.equal(calls.at(-1).cylinder_power_percent, signedPower);
        assert.equal(calls.at(-1).pulse_seconds, 0.5);
        assert.equal(calls.at(-1).receiver_confirmed, true);
        assert.equal(calls.at(-1).target_z, 90);
      }
    }
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
});
