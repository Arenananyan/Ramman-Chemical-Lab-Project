// Run with Node's test runner and Playwright Chromium installed.
const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");
let chromium;
try { ({ chromium } = require("playwright")); }
catch (error) { if (error.code !== "MODULE_NOT_FOUND") throw error; }
const webRoot = path.join(__dirname, "..", "webcams");

test("original pixel selection works at desktop and phone widths", {
  skip: !chromium && "Install Playwright and its Chromium browser to run this UI test."
}, async () => {
  const browser = await chromium.launch();
  try {
    for (const width of [1000, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 700 } });
      await page.route("http://lab.test/", route => route.fulfill({
        contentType: "text/html",
        body: '<!doctype html><meta name="viewport" content="width=device-width"><main style="width:min(100%,650px)"></main>'
      }));
      await page.goto("http://lab.test/");
      await page.evaluate(() => {
        window.el = id => document.getElementById(id);
        window.cameraSetupId = "camera";
      });
      await page.addStyleTag({ path: path.join(webRoot, "stereo.css") });
      await page.addScriptTag({ path: path.join(webRoot, "stereo.js") });
      await page.evaluate(async () => {
        const canvas = document.createElement("canvas");
        canvas.width = 1920;
        canvas.height = 1080;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "white";
        ctx.fillRect(0, 0, 1920, 1080);
        ctx.fillStyle = "magenta";
        ctx.fillRect(897, 507, 1, 1);
        const blob = await new Promise(resolve => canvas.toBlob(resolve));
        stereoCurrent = {
          id: "pair", threadId: "chat", setupId: "camera", when: Date.now(),
          imageSize: [1920, 1080], order: true, reference: {}, picks: [null, null], points: []
        };
        await stereoStore({ id: "pair", threadId: "chat", originals: [blob, blob, blob] });
        const attachment = renderStereoCapture(stereoCurrent, {
          threadId: "chat", onPick: () => {}, onChange: () => { throw new Error("Focus lost to redraw"); }
        });
        document.querySelector("main").append(attachment);
      });
      await page.waitForFunction(() => document.querySelector(".stereo-photo img")?.naturalWidth === 1920);
      const view = page.locator('[data-view="left"]');
      const image = view.locator("img");
      const coordinates = async () => (await view.locator(".stereo-pixel").textContent()).match(/\d+/g).map(Number);
      const box = await image.boundingBox();
      await image.click({ position: { x: Math.floor(897 * box.width / 1920), y: Math.floor(507 * box.height / 1080) } });
      for (const [axis, target, minus, plus] of [[0, 897, "ArrowLeft", "ArrowRight"], [1, 507, "ArrowUp", "ArrowDown"]]) {
        const delta = target - (await coordinates())[axis];
        for (let i = 0; i < Math.abs(delta); i++) await page.keyboard.press(delta > 0 ? plus : minus);
      }
      assert.deepEqual(await coordinates(), [897, 507]);
      assert.ok(await image.evaluate(img => document.activeElement === img));
      const lens = view.locator(".stereo-loupe");
      const centerRGBA = await lens.evaluate(canvas => Array.from(canvas.getContext("2d").getImageData(90, 90, 1, 1).data));
      assert.deepEqual(centerRGBA, [255, 0, 255, 255]);
      await lens.click({ position: { x: 102, y: 86 } });
      assert.deepEqual(await coordinates(), [900, 506]);
      await view.getByRole("button", { name: "One pixel down" }).click();
      assert.deepEqual(await coordinates(), [900, 507]);
      await page.locator('[data-view="right"] img').focus();
      await page.keyboard.press("Enter");
      assert.deepEqual(await page.evaluate(() => stereoCurrent.reference.A), [[900, 507], [960, 540]]);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.close();
    }
  } finally {
    await browser.close();
  }
});

test("image-only cap detection accepts swapped cameras and rejects empty or ambiguous scenes", {
  skip: !chromium && "Install Playwright Chromium to run this test."
}, async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.setContent("<body></body>");
    await page.evaluate(() => { window.el = () => null; });
    await page.addScriptTag({path: path.join(webRoot, "stereo.js")});
    const result = await page.evaluate(async () => {
      const frame = async centers => {
        const canvas = document.createElement("canvas");
        canvas.width = 480;
        canvas.height = 270;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#eee";
        ctx.fillRect(0, 0, 480, 270);
        ctx.fillStyle = "#b32d1c";
        for (const x of centers) {
          ctx.beginPath();
          ctx.ellipse(x, 120, 22, 18, 0, 0, 2*Math.PI);
          ctx.fill();
        }
        return new Promise(resolve => canvas.toBlob(resolve));
      };
      const first = await frame([100]), second = await frame([340]);
      const caps = await locateCaps([second, first]);
      const rejected = [];
      for (const centers of [[], [95, 220]]) {
        try { await locateCaps([first, await frame(centers)]); }
        catch (error) { rejected.push(error.message); }
      }
      return {centers: caps.map(cap => Math.round(cap.cx*480)), rejected};
    });
    assert.deepEqual(result.centers, [340,100]);
    assert.match(result.rejected[0], /Could not identify/);
    assert.match(result.rejected[1], /Several possible/);
  } finally { await browser.close(); }
});
