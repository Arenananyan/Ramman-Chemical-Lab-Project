// Isolated inspection UI; the test creates no physical camera or motion session.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright");
const webRoot = path.join(__dirname, "..", "webcams");

test("paired markers and table selections stay linked, including in Armenian on mobile", async () => {
  const browser = await chromium.launch();
  try {
    for (const [lang, width] of [["en", 1200], ["hy", 390]]) {
      const page = await browser.newPage({viewport: {width, height: 900}, reducedMotion: "reduce"});
      await page.route("http://slide.test/", route => route.fulfill({contentType: "text/html",
        body: '<meta name="viewport" content="width=device-width"><main><section id="slide-workspace"></section></main>'}));
      await page.goto("http://slide.test/");
      await page.evaluate(() => {
        window.el = id => document.getElementById(id);
        window.sides = ["left", "right"];
        window.live = () => false;
        window.cameraSetupId = "setup";
      });
      for (const css of ["style.css", "stereo.css"]) await page.addStyleTag({path: path.join(webRoot, css)});
      for (const js of ["stereo.js", "drop-workspace.js"]) await page.addScriptTag({path: path.join(webRoot, js)});
      await page.evaluate(async lang => {
        document.documentElement.lang = lang;
        const meta = {id:"pair", threadId:"thread", setupId:"setup", imageSize:[1920,1080], when:Date.now(),
          glassOutlines:[[[100,100],[320,115],[308,183],[92,167]],[[310,190],[550,176],[565,250],[315,266]]],
          glassTargetAvailable:true, drops:[
            {id:1,color:"blue",status:"matched",pixels:[[162,135],[371,214]],bed_xy_mm:[140,55],raman_xy_mm:[92,54]},
            {id:2,color:"unknown",status:"review",review_reason:"one_view",pixels:[[242,152],null],bed_xy_mm:null,raman_xy_mm:null}]};
        const thread = {mode:"printer",id:"thread",turns:[{capture:meta}]};
        stereoCurrent = meta;
        const canvas = document.createElement("canvas");
        canvas.width = 1920; canvas.height = 1080;
        const blob = await new Promise(resolve => canvas.toBlob(resolve));
        await stereoStore({id:meta.id,threadId:thread.id,originals:[blob,blob]});
        window.paint = () => renderSlideWorkspace(el("slide-workspace"), thread, {select:id=>{meta.selectedDropId=id; paint();}});
        paint();
      }, lang);
      const root = page.locator("#slide-workspace");
      assert.equal(await root.locator(".slide-contour").count(), 2);
      assert.equal(await root.locator(".slide-marker").count(), 3);
      assert.equal(await root.locator("table tbody tr").count(), 2);
      assert.equal(await root.locator("tr[data-drop-id='2'] .slide-match").textContent(),
        lang === "hy" ? "Միայն տեսախցիկ 1" : "Camera 1 only");
      await root.locator('.slide-marker[data-drop-id="1"]').last().click();
      assert.equal(await root.locator('.slide-marker[aria-pressed="true"]').count(), 2);
      assert.equal(await root.locator('tr.is-selected').getAttribute('data-drop-id'), "1");
      await root.locator('tr[data-drop-id="2"] button').focus();
      await page.keyboard.press("Enter");
      assert.equal(await root.locator('.slide-marker[aria-pressed="true"]').count(), 1);
      assert.equal(await root.locator('tr.is-selected').getAttribute('data-drop-id'), "2");
      assert.match(await root.getByRole("status").textContent(), lang === "hy" ? /միայն մեկ/ : /only one/);
      await page.evaluate(() => {analysisInFlight.set("pair","drops"); paint();});
      assert.equal(await root.locator(".is-analyzing").count(), 2);
      assert.equal(await root.locator(".slide-view").first().evaluate(v=>getComputedStyle(v,"::after").animationName), "none");
      await page.evaluate(() => {analysisInFlight.delete("pair"); paint();});
      assert.equal(await root.locator(".is-analyzing").count(), 0);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      await page.close();
    }
  } finally { await browser.close(); }
});
