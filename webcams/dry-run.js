"use strict";

const dryStartCommands = new Set(["start cylinder dry run", "run cylinder dry run", "cylinder dry run", "dry run", "գլանի փորձարկում"]);
const pumpRunStarts = new Set(["start cylinder pump run", "cylinder pump run", "run cylinder with pump", "run with pump on",
  "run it with the pump on", "run it with pump on", "run with the pump on", "գլանի ցիկլ պոմպով"]);
const dryCommands = new Set(["approve dry preparation", "capture dry cylinder", "preview dry run", "approve dry run",
  "cancel dry run", "approve cylinder pulse", "return without pulse", "cylinder run status"]);

function dryCommand(text, thread) {
  if (dryStartCommands.has(text)) return "start cylinder dry run";
  if (pumpRunStarts.has(text)) return "start cylinder pump run";
  if (thread?.dry && text === "cancel") return "cancel dry run";
  return dryCommands.has(text) ? text : null;
}

function matchedDryApex(mark) {
  const pixels = mark?.pixels;
  if (mark?.matched === false || !Number.isFinite(mark?.height_above_paper_mm) ||
      !Array.isArray(pixels) || pixels.length !== 2 ||
      !pixels.every(p => Array.isArray(p) && p.length === 2 &&
        Number.isFinite(p[0]) && p[0] >= 0 && p[0] < 1920 &&
        Number.isFinite(p[1]) && p[1] >= 0 && p[1] < 1080)) return null;
  return mark;
}

function rememberDryResult(thread, turn, result, captureId) {
  turn.messages.push(...(result.messages || []));
  const off = result.messages?.find(message => message.role === "Pump" && message.text === "Arduino confirmed pump output OFF.");
  if (off) { ++pumpEpoch; pumpDisplay(null, off.text); }
  thread.runId = result.run_id;
  thread.phase = result.phase;
  thread.meshClearRequired = result.phase === "awaiting" && result.mesh_clear_required === true;
  thread.loopStage = thread.loopCaptureId = null;
  thread.approvalTurnId = result.phase === "awaiting" ? turn.id : null;
  const selected = thread.dry?.pumpChannel;
  // Older desks only support pump 1 and omit the channel in their replies.
  const channel = result.cylinder_pump_channel === undefined ? 1 : result.cylinder_pump_channel;
  const power = result.cylinder_power_percent === undefined ? 100 : result.cylinder_power_percent;
  const reviewingPump = ["review", "at_target"].includes(result.dry_stage)
    && (result.pump_enabled === true || thread.dry?.pumpEnabled === true);
  const pumpMismatch = reviewingPump && (result.pump_enabled !== true || ![1, 2].includes(channel)
    || (selected != null && selected !== channel)
    || !Number.isInteger(power) || power === 0 || Math.abs(power) > 100
    || (thread.dry?.pumpPower != null && power !== thread.dry.pumpPower));
  thread.dry = thread.approvalTurnId && !thread.meshClearRequired ? {
    stage: result.dry_stage, captureId, motion: result.motion,
    xy: result.cap_xy, heightAbovePaper: result.cap_height_above_paper_mm, targetZ: result.target_z,
    apexHeight: matchedDryApex(result.apex_mark)?.height_above_paper_mm,
    minZ: result.z_min_exclusive, maxZ: result.z_max_exclusive,
    pumpEnabled: result.pump_enabled === true || reviewingPump, pulseSeconds: result.pulse_seconds,
    pumpChannel: pumpMismatch ? selected : channel, pumpPower: pumpMismatch ? thread.dry?.pumpPower : power, pumpMismatch,
    pulseUnavailable: result.pulse_unavailable === true
  } : null;
  saveThread(thread);
}

async function performDryTurn(command, thread, turn, evidence) {
  const stillHere = () => conversation === thread && !deleting.has(thread.id);
  const send = (text, fields = {}) => stereoPost(text, {thread_id: thread.id, run_id: thread.runId, ...fields});
  if (command === "cylinder run status") {
    const result = await send(command);
    if (!result.run_id && !thread.pumpDecisionPending && thread.dry && !thread.dry.pumpEnabled) {
      turn.messages.push({role: "Printer", text: "No pump run is active in this chat."});
      return;
    }
    if (result.phase !== "awaiting" && !result.messages?.length) {
      const text = !result.run_id ? "No pump run is active in this chat." :
        result.phase === "completed" ? "The printer reports this cylinder run completed." :
        "The cylinder run stopped. Check the printer position and pump output.";
      turn.messages.push({role: "Printer", text});
    }
    thread.pumpDecisionPending = null;
    rememberDryResult(thread, turn, result, result.capture_id || thread.dry?.captureId);
    return;
  }
  if (thread.pumpDecisionPending) throw new Error(translate("Check the cylinder run status before continuing."));
  if (thread.dry?.pumpMismatch && ["approve dry run", "approve cylinder pulse"].includes(command)) {
    throw new Error(translate("The controller could not confirm the selected pump."));
  }
  if (["start cylinder dry run", "start cylinder pump run"].includes(command) && thread.phase === "awaiting") {
    throw new Error(translate("Review or cancel the pending action before starting another loop."));
  }
  if (thread.dry?.stage === "at_target" && command === "cancel dry run") {
    throw new Error(translate("Use Return without pulse to lift and go home."));
  }
  if (command !== "capture dry cylinder") {
    const fields = {...evidence};
    if (command === "preview dry run" || command === "approve dry run") {
      const capture = currentStereo(thread.id);
      if (!capture || thread.dry?.captureId !== capture.id || capture.registration !== "replacement-bed") {
        throw new Error(translate("Cancel this run and take a fresh pair."));
      }
      Object.assign(fields, stereoKeys(capture));
    }
    const pumpMotion = thread.dry?.pumpEnabled && ["approve dry preparation", "approve dry run", "approve cylinder pulse", "return without pulse"].includes(command);
    if (pumpMotion || command === "start cylinder pump run") {
      // A physical request may reach the server even if this tab reloads before its reply.
      thread.pumpDecisionPending = turn.id;
      saveThread(thread);
    }
    const result = await send(command, fields);
    thread.pumpDecisionPending = null;
    rememberDryResult(thread, turn, result, fields.capture_id);
    if (result.phase !== "awaiting" || result.dry_stage !== "capture") return;
  }
  if (!stillHere() || thread.dry?.stage !== "capture") return;
  await runStereoAction("capture pair", {
    threadId: thread.id, dryRunId: thread.runId,
    attach: meta => { turn.capture = meta; },
    onChange: () => { saveThread(thread); if (stillHere()) renderWorkspace(); }
  });
  const capture = currentStereo(thread.id);
  if (!stillHere() || !capture || capture.id !== turn.capture?.id || capture.poseError) {
    throw new Error(capture?.poseError || translate("Return to the capture chat and capture again."));
  }
  const record = await stereoRecord(capture.id);
  if (!record) throw new Error(translate("The original camera frames are unavailable."));
  const frames = await Promise.all(record.originals.slice(0, 2).map(frameBase64));
  if (!stillHere() || currentStereo(thread.id) !== capture) throw new Error(translate("Return to the capture chat and capture again."));
  const result = await send("detect dry cylinder", {...stereoKeys(capture), frames});
  if (result.marks) capture.marks = result.marks;
  capture.apexPixels = matchedDryApex(result.apex_mark)?.pixels;
  if (result.image_caps) capture.imageCaps = result.image_caps;
  rememberDryResult(thread, turn, result, capture.id);
}

function pumpTargetDecision(thread, body, actions) {
  const dry = thread.dry;
  const busy = isSending(thread);
  const check = node("input");
  check.type = "checkbox";
  check.disabled = busy;
  const label = node("label", "check-label");
  label.append(check, node("span", "", translate(dry.pumpChannel === 2
    ? "I verified pump 2 will discharge into an open receiver or catch cup in the selected direction."
    : "I verified pump 1 will discharge into an open receiver or catch cup in the selected direction.")));
  const pulse = control("Pulse once and return home", () => {
    if (check.checked && !isSending(thread)) {
      sendExperiment("approve cylinder pulse", "Pulse once and return home", null,
        {target_z: dry.targetZ, pulse_seconds: dry.pulseSeconds,
          cylinder_pump_channel: dry.pumpChannel ?? 1, cylinder_power_percent: dry.pumpPower ?? 100, receiver_confirmed: true});
    }
  }, "button primary");
  pulse.disabled = true;
  check.onchange = () => { pulse.disabled = busy || !check.checked; };
  if (dry.pulseUnavailable || dry.pumpMismatch) {
    body.append(node("p", "", translate("The pulse is unavailable. Lift and return home.")));
  } else {
    body.append(label);
    actions.append(pulse);
  }
  const retreat = control("Return without pulse", () => sendExperiment("return without pulse", "Return without pulse"));
  retreat.disabled = busy;
  actions.append(retreat);
}

function withdrawParkedPulse() {
  for (const thread of historyEntries) {
    if (thread.dry?.stage === "at_target") {
      thread.dry.pulseUnavailable = true;
      saveThread(thread);
    }
  }
}

function dryApprovalCard(thread) {
  const dry = thread.dry;
  const headings = {prepare: "Review the camera-position move", capture: "Capture the cylinder",
    target: dry.pumpEnabled ? "Choose the nozzle Z, pump and pulse duration" : "Choose the nozzle Z",
    review: dry.pumpEnabled ? "Review the approach" : "Review the pump-off dry run",
    at_target: "Confirm the pump pulse at the target"};
  const card = node("section", "card");
  card.id = "position-check";
  const body = node("div", "card-body");
  const actions = node("div", "actions");
  card.append(node("h3", "card-heading", translate(headings[dry.stage] || "Cylinder dry run · pump off")), body);
  const validCapture = dry.captureId && currentStereo(thread.id)?.id === dry.captureId;
  const cancel = control("Cancel", () => sendExperiment("cancel dry run", dry.pumpEnabled ? "Cancel cylinder run" : "Cancel dry run"));
  const busy = isSending(thread);
  cancel.disabled = busy;
  if (dry.motion) {
    const path = node("ol", "dry-path");
    for (const waypoint of dry.motion.split(" → ")) path.append(node("li", "", waypoint));
    body.append(path);
  }
  if (dry.xy) body.append(node("p", "dry-coordinates", translate("Cap center") +
    ` · X ${dry.xy[0].toFixed(2)}, Y ${dry.xy[1].toFixed(2)} mm`));
  if (dry.pumpMismatch) body.append(node("p", "response-error", translate("The controller could not confirm the selected pump.")));
  if (dry.pumpEnabled && !dry.pumpMismatch && Number.isFinite(dry.pulseSeconds) && Number.isFinite(dry.targetZ)) {
    const power = dry.pumpPower ?? 100;
    const direction = translate(power > 0 ? "Forward" : "Reverse");
    body.append(node("strong", "", `${pumpName(dry.pumpChannel ?? 1)} · ${direction} ${Math.abs(power)}% · Z ${dry.targetZ} mm · ` +
      translate("Planned pulse") + ` ${dry.pulseSeconds} s`));
    if (dry.stage === "review") body.append(node("p", "", translate("The pump waits for a separate approval at the target.")));
  }
  if (dry.stage === "target" || dry.stage === "review") {
    const marked = Number.isFinite(dry.apexHeight);
    const height = marked ? dry.apexHeight : dry.heightAbovePaper;
    if (Number.isFinite(height)) {
      const label = marked ? "Marked top above the paper" : "Estimated dome height above the paper";
      body.append(node("strong", "dry-height", translate(label) + ` · ${height.toFixed(1)} mm`));
    }
    const detail = marked ? "" : translate("The black dot could not be matched in both views.") + " ";
    body.append(node("p", "", detail + translate("The printer measures Z from its own zero.")));
  }
  if (dry.stage === "at_target" && dry.pumpEnabled) {
    pumpTargetDecision(thread, body, actions);
    body.append(actions);
    return card;
  }
  if (["target", "review"].includes(dry.stage) && !validCapture) {
    body.append(node("p", "response-error", translate("Cancel this run and take a fresh pair.")));
  } else if (dry.stage === "target") {
    const form = node("form", "dry-target");
    const label = node("label", "", translate("Absolute printer Z (mm)"));
    const input = node("input");
    input.type = "number"; input.step = "0.001"; input.required = true;
    input.inputMode = "decimal"; input.autocomplete = "off"; input.disabled = busy;
    label.append(input);
    const hint = node("small", "", translate("Enter the printer height you verified above this cap."));
    if (Number.isFinite(dry.minZ) && Number.isFinite(dry.maxZ)) {
      hint.append(` ${dry.minZ} < Z < ${dry.maxZ} mm.`);
    }
    form.append(label, hint);
    const channel = node("select");
    const pulse = node("input");
    const direction = node("select");
    const power = node("input");
    if (dry.pumpEnabled) {
      const channelLabel = node("label", "", translate("Cylinder pump"));
      channel.add(new Option(pumpName(1), "1"));
      channel.add(new Option(pumpName(2), "2"));
      channel.value = String(dry.pumpChannel ?? 1);
      channel.disabled = busy;
      channel.onchange = () => { dry.pumpChannel = Number(channel.value); saveThread(thread); };
      channelLabel.append(channel);
      form.append(channelLabel);
      const directionLabel = node("label", "", translate("Direction"));
      direction.setAttribute("aria-label", translate("Direction"));
      direction.add(new Option(translate("Forward"), "1"));
      direction.add(new Option(translate("Reverse"), "-1"));
      direction.value = (dry.pumpPower ?? 100) < 0 ? "-1" : "1";
      direction.disabled = busy;
      directionLabel.append(direction);
      const powerLabel = node("label", "", translate("Power (%)"));
      power.type = "number"; power.min = "1"; power.max = "100"; power.step = "1";
      power.required = true; power.disabled = busy; power.value = String(Math.abs(dry.pumpPower ?? 100));
      powerLabel.append(power);
      form.append(directionLabel, powerLabel);
      pulse.type = "number"; pulse.step = "0.001"; pulse.min = "0.1"; pulse.max = "2";
      pulse.inputMode = "decimal"; pulse.required = true; pulse.autocomplete = "off"; pulse.disabled = busy;
      const pulseLabel = node("label", "", translate("Pump pulse duration (seconds)") + " · 0.1–2");
      pulseLabel.append(pulse);
      form.append(pulseLabel);
    }
    const previewLabel = dry.pumpEnabled ? "Preview approach and pulse" : "Preview dry run";
    const preview = node("button", "button primary", translate(previewLabel));
    preview.type = "submit"; preview.disabled = true;
    form.oninput = () => {
      preview.disabled = busy || !input.validity.valid || !Number.isFinite(input.valueAsNumber)
        || !(input.valueAsNumber > dry.minZ && input.valueAsNumber < dry.maxZ)
        || (dry.pumpEnabled && (!pulse.validity.valid || !Number.isFinite(pulse.valueAsNumber) || !power.validity.valid));
    };
    form.onsubmit = event => {
      event.preventDefault();
      if (!preview.disabled) {
        const values = {target_z: input.valueAsNumber};
        if (dry.pumpEnabled) {
          values.pulse_seconds = pulse.valueAsNumber;
          dry.pumpChannel = Number(channel.value);
          values.cylinder_pump_channel = dry.pumpChannel;
          dry.pumpPower = Number(direction.value) * power.valueAsNumber;
          values.cylinder_power_percent = dry.pumpPower;
        }
        sendExperiment("preview dry run", previewLabel, null, values);
      }
    };
    actions.append(preview, cancel);
    form.append(actions);
    body.append(form);
    return card;
  } else if (dry.stage === "prepare" || (dry.stage === "review" && !dry.pumpMismatch)) {
    const final = dry.stage === "review";
    const check = node("input");
    check.type = "checkbox"; check.disabled = busy;
    const label = node("label", "check-label");
    const checkText = final
      ? translate("I verified clearance for the nozzle and tubing along this route at printer Z") + ` ${dry.targetZ} mm.`
      : translate("I checked that the lift and travel path to the camera position are clear.");
    label.append(check, node("span", "", checkText));
    body.append(label);
    const caption = final ? (dry.pumpEnabled ? "Move to target with pump off" : "Run with pump off") : "Move to camera position";
    const approve = control(caption, () => {
      if (!check.checked || isSending(thread)) return;
      const evidence = {clearance_confirmed: true};
      if (final) evidence.target_z = dry.targetZ;
      if (final && dry.pumpEnabled) {
        evidence.pulse_seconds = dry.pulseSeconds;
        evidence.cylinder_pump_channel = dry.pumpChannel ?? 1;
        evidence.cylinder_power_percent = dry.pumpPower ?? 100;
      }
      sendExperiment(final ? "approve dry run" : "approve dry preparation", caption, null, evidence);
    }, "button primary");
    approve.disabled = true;
    check.onchange = () => { approve.disabled = busy || !check.checked; };
    actions.append(approve);
  } else if (dry.stage === "capture" && !busy) {
    actions.append(control("Capture the cylinder", () => sendExperiment("capture dry cylinder", "Capture the cylinder")));
  }
  actions.append(cancel);
  body.append(actions);
  return card;
}
