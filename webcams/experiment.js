"use strict";

const experimentMode = el("experiment-mode");
const simulationLayout = el("simulation-layout");
const chatInput = el("chat-input");
const chatLog = el("chat-log");
const main = el("main");
const root = document.documentElement;
const startCommands = ["start", "start demo", "run demo", "start experiment"];

const armenian = {
  "New chat": "Նոր զրույց",
  "Your workspace": "Աշխատանքային տարածք",
  "Your experiments will appear here.": "Այստեղ կերևան քո փորձերը։",
  "Run mode": "Փորձի ռեժիմ",
  "Simulation": "Սիմուլյացիա",
  "Printer control": "Տպիչի կառավարում",
  "Enter move X Y Z [SPEED] to review a path. Use mm for position and mm/s for speed.": "Ուղին նախադիտելու համար գրիր move X Y Z [SPEED]։ Դիրքը՝ մմ-ով, արագությունը՝ մմ/վ-ով։",
  "Pump commands are pump on, pump off, and pump pulse SECONDS.": "Պոմպի հրամաններն են pump on, pump off և pump pulse SECONDS։",
  "Pump off": "Անջատել պոմպը",
  "Manual pump active": "Պոմպը ձեռքով միացված է",
  "Pump connection lost. Use pump off to confirm the output state.": "Պոմպի կապը կորել է։ Ելքի վիճակը հաստատելու համար գրիր pump off։",
  "Live hardware": "Իրական սարքեր",
  "Vessel layout": "Անոթների դասավորություն",
  "Shorter vessel on the left": "Ցածր անոթը՝ ձախում",
  "Shorter vessel on the right": "Ցածր անոթը՝ աջում",
  "Camera ↗": "Տեսախցիկ ↗",
  "Yerevan State University": "Երևանի պետական համալսարան",
  "Synthetic simulation": "Սիմուլյացիա",
  "Stop simulation": "Դադարեցնել սիմուլյացիան",
  "PHOTONICSAI LAB · YEREVAN STATE UNIVERSITY": "PHOTONICSAI LAB · ԵՐԵՎԱՆԻ ՊԵՏԱԿԱՆ ՀԱՄԱԼՍԱՐԱՆ",
  "Find the": "Գտիր",
  "shorter vessel.": "ավելի ցածր անոթը։",
  "Measure two vessels and approve a single simulated water pulse.": "Չափիր երկու անոթները և հաստատիր պոմպի մեկ սիմուլյացված իմպուլսը։",
  "Run left layout": "Գործարկել ձախ դասավորությունը",
  "Run right layout": "Գործարկել աջ դասավորությունը",
  "Experiment status": "Փորձի վիճակը",
  "Check the current run": "Տես ընթացիկ փորձի վիճակը",
  "Scientist, manager and experimenter": "Գիտնական, կառավարող և փորձարար",
  "Live hardware setup": "Իրական սարքերի կարգավորում",
  "I checked camera order, placed the water-test cylinder, and cleared the lift and travel path.": "Ստուգել եմ տեսախցիկների հերթը, տեղադրել եմ անոթը և ազատել գլխիկի շարժման ուղին։",
  "Start live demo": "Սկսել փորձը սարքերով",
  "Camera setup": "Տեսախցիկների կարգավորում",
  "Activity trace": "Քայլերի գրանցում",
  "Vessels by measured height": "Անոթներն ըստ չափված բարձրության",
  "Vessel": "Անոթ",
  "Height (mm)": "Բարձրություն (մմ)",
  "Selected": "Ընտրված",
  "Review the head position": "Ստուգիր գլխիկի դիրքը",
  "Review the move": "Ստուգիր շարժման ուղին",
  "Approval required": "Պահանջվում է հաստատում",
  "Approve pulse": "Հաստատել իմպուլսը",
  "Approve move": "Հաստատել շարժումը",
  "Confirm only after checking that the full path is clear.": "Հաստատիր, երբ տեղում ստուգես, որ ամբողջ ուղին ազատ է։",
  "Cancel command": "Չեղարկել հրամանը",
  "Message the coordinator": "Գրել համակարգողին",
  "Try start demo or status": "Փորձիր start demo կամ status",
  "Try status or move X Y Z [SPEED]": "Փորձիր status կամ move X Y Z [SPEED]",
  "Ask your lab to do something…": "Առաջադրանք տուր լաբին…",
  "Photonics assistant": "Photonics օգնական",
  "Start the water demo or check the run from here.": "Այստեղից սկսիր ջրային փորձը կամ ստուգիր դրա վիճակը։",
  "Start demo": "Սկսել փորձը",
  "Check status": "Ստուգել վիճակը",
  "Experiment records are saved locally.": "Փորձի գրանցումները պահվում են համակարգչում։",
  "Review the head position before pumping.": "Պոմպը միացնելուց առաջ ստուգիր գլխիկի դիրքը։",
  "Review the path before moving.": "Շարժումից առաջ ստուգիր ուղին։",
  "Ready": "Պատրաստ է",
  "Working…": "Ընթացքի մեջ է…",
  "Awaiting confirmation": "Սպասում է հաստատման",
  "Cancelled": "Չեղարկված է",
  "Complete": "Ավարտված է",
  "Position check expired": "Հաստատման ժամանակը սպառվել է",
  "Stopped": "Կանգնեցված է",
  "Waiting for the experiment response…": "Սպասում ենք փորձի պատասխանին…",
  "Approve one simulated 0.5-second pump pulse.": "Հաստատիր պոմպի մեկ 0.5 վայրկյանանոց սիմուլյացված իմպուլսը։",
  "Confirm the head position to run one water pulse.": "Հաստատիր գլխիկի դիրքը՝ պոմպի մեկ իմպուլս տալու համար։",
  "Simulation complete.": "Սիմուլյացիան ավարտվեց։",
  "Run cancelled. The pump stayed off.": "Փորձը չեղարկվեց։ Պոմպը մնաց անջատված։",
  "Scientist": "Գիտնական",
  "Local command mode": "Տեղային հրամաններ",
  "Experiment service unavailable.": "Փորձի ծառայությունն անհասանելի է։",
  "Switch to dark mode": "Միացնել մուգ տեսքը",
  "Switch to light mode": "Միացնել բաց տեսքը",
  "Open workspace sidebar": "Բացել կողային վահանակը",
  "Close sidebar": "Փակել կողային վահանակը",
  "Send command": "Ուղարկել հրամանը",
  "Open Photonics assistant": "Բացել Photonics օգնականը",
  "Close assistant": "Փակել օգնականը"
};

const phases = {
  idle: "Ready", awaiting: "Awaiting confirmation", cancelled: "Cancelled",
  completed: "Complete", expired: "Position check expired", failed: "Stopped"
};
const newConversation = () => ({title: "", runId: null, mode: null, phase: "idle", messages: [], summary: "", simulation: null});

let language = "en";
try { language = localStorage.getItem("labLanguage") === "hy" ? "hy" : "en"; } catch {}
let conversation = newConversation();
let historyEntries = [];
let sending = false;
let serviceConfig;
let serviceUnavailable = false;
let pumpToken = null;

try {
  const saved = JSON.parse(sessionStorage.getItem("rammanWorkspace"));
  if (Array.isArray(saved?.entries)) {
    historyEntries = saved.entries;
    conversation = historyEntries[saved.active] || conversation;
    experimentMode.value = conversation.mode || "simulation";
  }
} catch {}

const translate = text => language === "hy" ? (armenian[text] || text) : text;
const isSimulation = () => experimentMode.value === "simulation";
const isPrinter = () => experimentMode.value === "printer";
const isAwaiting = () => conversation.phase === "awaiting" && conversation.mode === experimentMode.value;
const simulationOnly = () => Boolean(serviceConfig?.simulation_only);

function saveHistory() {
  try {
    sessionStorage.setItem("rammanWorkspace", JSON.stringify({
      entries: historyEntries, active: historyEntries.indexOf(conversation)
    }));
  } catch {}
}

function historyIcon() {
  const namespace = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  icon.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-chat");
  icon.append(use);
  return icon;
}

function renderHistory() {
  el("history-empty").hidden = historyEntries.length > 0;
  el("history").replaceChildren(...historyEntries.map(entry => {
    const button = document.createElement("button");
    const label = document.createElement("span");
    button.type = "button";
    button.className = "history-item";
    button.disabled = sending || isAwaiting();
    button.setAttribute("aria-current", String(entry === conversation));
    label.textContent = translate(entry.title);
    button.append(historyIcon(), label);
    button.addEventListener("click", () => {
      conversation = entry;
      restoreRunMode();
      saveHistory();
      setSidebar(false);
      renderWorkspace();
      main.scrollTop = 0;
    });
    return button;
  }));
}

function restoreRunMode() {
  const mode = conversation.mode || "simulation";
  experimentMode.value = serviceConfig && mode !== "simulation" && !serviceConfig[`${mode}_available`]
    ? "simulation" : mode;
}

function addTraceMessage({role, text}) {
  const line = document.createElement("div");
  const speaker = document.createElement("strong");
  const body = document.createElement("p");
  line.className = "chat-line";
  speaker.textContent = translate(role);
  body.textContent = text;
  line.append(speaker, body);
  chatLog.append(line);
}

function renderMeasurements() {
  const measurement = conversation.simulation;
  el("measurements-card").hidden = !measurement?.vessels?.length;
  el("vessel-rows").replaceChildren();
  if (!measurement?.vessels?.length) return;
  const sorted = [...measurement.vessels].sort((first, second) => first.height_mm - second.height_mm);
  for (const vessel of sorted) {
    const row = document.createElement("tr");
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = vessel.id;
    if (vessel.id === measurement.selected_vessel) {
      const tag = document.createElement("span");
      tag.className = "vessel-tag";
      tag.textContent = translate("Selected");
      name.append(tag);
      row.classList.add("selected");
    }
    row.append(name);
    for (const value of [vessel.height_mm, vessel.x_mm, vessel.y_mm]) {
      const cell = document.createElement("td");
      cell.textContent = String(value);
      row.append(cell);
    }
    el("vessel-rows").append(row);
  }
}

function renderWorkspace() {
  const awaiting = isAwaiting();
  const simulation = isSimulation();
  const printer = isPrinter();
  const hasConversation = Boolean(conversation.title);
  const locked = sending || awaiting;
  el("simulated-starters").hidden = !simulation;
  el("live-controls").hidden = experimentMode.value !== "live" || !serviceConfig?.live_available;
  el("printer-controls").hidden = !printer || hasConversation;
  el("camera-panel").hidden = simulationOnly() || (experimentMode.value !== "live" && !el("camera-panel").open);
  el("empty-state").hidden = hasConversation || !simulation;
  el("conversation").hidden = !hasConversation;
  el("conversation-title").textContent = translate(conversation.title);
  el("mode-text").textContent = translate(printer ? "Printer control" : simulation ? "Synthetic simulation" : "Live hardware");
  el("composer-hint").textContent = translate(printer ? "Try status or move X Y Z [SPEED]" : "Try start demo or status");
  el("assistant-description").textContent = translate(printer
    ? "Enter move X Y Z [SPEED] to review a path. Use mm for position and mm/s for speed."
    : "Start the water demo or check the run from here.");
  el("assistant-start").hidden = printer;
  el("experiment-records").hidden = printer;
  el("composer-reminder").textContent = translate(printer
    ? "Review the path before moving." : "Review the head position before pumping.");
  el("stop-run").hidden = !simulation;
  el("stop-run").disabled = !awaiting || sending;
  el("stop-run").setAttribute("aria-label", translate("Stop simulation"));
  el("pump-off").setAttribute("aria-label", translate("Pump off"));
  el("run-phase").textContent = translate(sending ? "Working…" : phases[conversation.phase] || conversation.phase);
  el("position-check").hidden = !awaiting;
  el("approval-heading").textContent = translate(printer ? "Review the move" : "Review the head position");
  el("approve-position").textContent = translate(printer ? "Approve move" : "Approve pulse");
  el("approve-position").disabled = sending;
  el("reject-position").disabled = sending;
  el("send").disabled = sending;
  el("new-chat").disabled = locked;
  el("start-live").disabled = locked || !el("live-confirmed").checked;
  experimentMode.disabled = locked;
  simulationLayout.disabled = locked;
  el("simulation-controls").hidden = !simulation;
  el("mode-setting").hidden = simulationOnly();
  el("open-cameras").hidden = simulationOnly() || !serviceConfig;
  el("experiment-engine").textContent = serviceConfig
    ? (simulation ? translate("Scientist") + " · " + serviceConfig.scientist_engine
      : (!printer && serviceConfig.groq_model ? "Groq · " + serviceConfig.groq_model : translate("Local command mode")))
    : "";
  const availability = serviceUnavailable ? translate("Experiment service unavailable.") :
    (!printer && !simulationOnly() && !serviceConfig?.live_available ? serviceConfig?.reason : "");
  el("experiment-availability").hidden = !availability;
  el("experiment-availability").textContent = availability || "";
  for (const button of document.querySelectorAll("[data-start-layout], [data-command]")) {
    button.disabled = sending || (awaiting && (button.dataset.startLayout || button.dataset.command === "start demo"));
  }

  chatLog.replaceChildren();
  conversation.messages.forEach(addTraceMessage);
  el("run-summary").textContent = translate(conversation.summary);
  renderMeasurements();
  const target = conversation.simulation?.target_mm;
  const selected = conversation.simulation?.selected_vessel;
  const position = selected && target?.length === 3
    ? `${translate("Vessel")} ${selected} · X ${target[0]}, Y ${target[1]}, Z ${target[2]} ${language === "hy" ? "մմ" : "mm"}. `
    : "";
  el("approval-detail").textContent = printer
    ? `${conversation.motion || ""} ${translate("Confirm only after checking that the full path is clear.")}`
    : position + translate(simulation
      ? "Approve one simulated 0.5-second pump pulse."
      : "Confirm the head position to run one water pulse.");
  renderHistory();
}

function applyLanguage() {
  root.lang = language;
  for (const element of document.querySelectorAll("[data-label]")) {
    element.textContent = translate(element.dataset.label);
  }
  const switcher = el("language-toggle");
  switcher.textContent = language === "hy" ? "English" : "Հայերեն";
  switcher.setAttribute("aria-label", language === "hy" ? "Switch to English" : "Switch to Armenian");
  chatInput.placeholder = translate("Ask your lab to do something…");
  for (const id of ["open-sidebar", "close-sidebar", "drawer-backdrop", "send", "mascot-trigger", "mascot-close"]) {
    const button = el(id);
    button.dataset.ariaLabel ||= button.getAttribute("aria-label");
    button.setAttribute("aria-label", translate(button.dataset.ariaLabel));
  }
  applyTheme();
  renderWorkspace();
}

function applyTheme() {
  const dark = root.dataset.theme === "dark";
  el("theme-toggle").setAttribute("aria-pressed", String(dark));
  el("theme-toggle").setAttribute("aria-label", translate(dark ? "Switch to light mode" : "Switch to dark mode"));
  el("theme-icon").setAttribute("href", dark ? "#i-sun" : "#i-theme");
  document.querySelector('meta[name="theme-color"]').content = dark ? "#09130e" : "#fdfefd";
}

function setSidebar(open, restoreFocus = false) {
  el("sidebar").classList.toggle("is-open", open);
  el("drawer-backdrop").hidden = !open;
  el("open-sidebar").setAttribute("aria-expanded", String(open));
  if (open) el("close-sidebar").focus();
  if (restoreFocus) el("open-sidebar").focus();
}

function setMascot(open, restoreFocus = false) {
  el("mascot-panel").hidden = !open;
  el("mascot-trigger").setAttribute("aria-expanded", String(open));
  if (open) el("mascot-close").focus();
  if (restoreFocus) el("mascot-trigger").focus();
}

function openCameras() {
  if (simulationOnly()) return;
  setSidebar(false);
  const panel = el("camera-panel");
  panel.hidden = false;
  panel.open = true;
  panel.scrollIntoView({block: "nearest"});
}

function frameBase64(canvas) {
  return png(canvas).then(blob => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(new Error("Could not read the captured frame."));
    reader.readAsDataURL(blob);
  }));
}

async function demoFrames() {
  if (!sides.every(side => live(side) && videos[side].readyState >= 2 &&
      videos[side].videoWidth === 1024 && videos[side].videoHeight === 576)) {
    throw new Error("Connect both cameras in Calibrated pair mode at 1024 × 576.");
  }
  // Capture calibrated, unadjusted frames before any printer movement.
  const frames = sides.map(side => {
    const canvas = document.createElement("canvas");
    canvas.width = 1024;
    canvas.height = 576;
    drawExposure(canvas, videos[side], 1);
    return frameBase64(canvas);
  });
  return Promise.all(frames);
}

async function postExperiment(path, request) {
  const response = await fetch(path, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(request)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Experiment request failed.");
  return result;
}

function setPumpSession(token, message = "") {
  pumpToken = token;
  el("pump-off").hidden = !token;
  el("pump-status").hidden = !(token || message);
  el("pump-status").textContent = translate(token ? "Manual pump active" : message);
  if (token) setTimeout(() => pumpHeartbeat(token), 500);
}

async function pumpHeartbeat(token) {
  if (pumpToken !== token) return;
  try {
    const result = await postExperiment("/experiment/pump-keepalive", {token});
    if (result.active) {
      if (pumpToken === token) setTimeout(() => pumpHeartbeat(token), 500);
      return;
    }
  } catch {}
  if (pumpToken === token) setPumpSession(null, "Pump connection lost. Use pump off to confirm the output state.");
}

async function stopManualPump() {
  if (!pumpToken) return;
  setPumpSession(null);
  try {
    const result = await postExperiment("/experiment/chat", {text: "pump off", mode: "printer"});
    if (!pumpToken) setPumpSession(null, result.messages.at(-1).text);
  } catch (error) {
    if (!pumpToken) setPumpSession(null, error.message);
  }
}

async function sendExperiment(text, label = text) {
  if (sending || !text) return;
  const mode = experimentMode.value;
  const intent = text.toLowerCase().replace(/[^a-z0-9 ]/g, "").trim();
  const starting = mode === "printer" ? /^move\s/i.test(text) : startCommands.includes(intent);
  const cameraCommand = mode === "printer" && ["camera", "connect cameras", "capture pair"].includes(intent);
  if (mode === "printer" && /^pump\s+off$/i.test(text)) setPumpSession(null);
  if (isAwaiting() && starting) return;
  if (!conversation.title) {
    historyEntries.unshift(conversation);
    historyEntries = historyEntries.slice(0, 20);
  }

  if (!conversation.title || starting) conversation.title = label;
  if (mode === "printer") conversation.mode = mode;
  conversation.messages.push({role: "You", text: label});
  conversation.summary = "Waiting for the experiment response…";
  if (starting) conversation.simulation = null;
  sending = true;
  setMascot(false);
  renderWorkspace();
  main.scrollTop = 0;

  try {
    if (cameraCommand) {
      openCameras();
      if (intent === "connect cameras") await connect();
      const message = intent === "capture pair" ? await capture()
        : intent === "connect cameras" ? el("status").textContent
        : "Camera panel opened. Use connect cameras or capture pair.";
      conversation.messages.push({role: "Camera", text: message});
      conversation.summary = message;
      return;
    }
    const request = {text, mode, run_id: conversation.runId};
    if (mode === "simulation") request.layout = simulationLayout.value;
    if (mode === "live" && starting) {
      if (!el("live-confirmed").checked) throw new Error("Check the live setup before starting.");
      request.verified_setup = true;
      request.frames = await demoFrames();
      el("live-confirmed").checked = false;
    }

    const result = await postExperiment("/experiment/chat", request);
    if (result.pump_token) setPumpSession(result.pump_token);
    conversation.messages.push(...result.messages);
    if (!conversation.runId || starting || conversation.runId === result.run_id) {
      conversation.runId = result.run_id;
      conversation.mode = result.mode || (mode === "printer" || result.run_id ? mode : null);
      conversation.phase = result.phase;
      conversation.simulation = result.simulation || conversation.simulation;
      conversation.motion = result.motion || null;
    }
    const selected = result.messages.find(entry => entry.role.startsWith("Scientist"));
    const last = result.messages.at(-1)?.text || "";
    conversation.summary = starting && result.phase === "awaiting" && selected ? selected.text : last;
  } catch (error) {
    if (error.message.startsWith("There is no matching ")) {
      conversation.runId = null;
      conversation.phase = "idle";
    }
    conversation.messages.push({role: "Coordinator", text: error.message});
    conversation.summary = error.message;
  } finally {
    sending = false;
    renderWorkspace();
    saveHistory();
    if (isAwaiting() && starting) {
      el("position-check").scrollIntoView({block: "nearest"});
    }
  }
}

function newChat() {
  if (sending || isAwaiting()) return;
  conversation = newConversation();
  chatInput.value = "";
  el("activity-trace").open = false;
  setSidebar(false);
  renderWorkspace();
  saveHistory();
  chatInput.focus();
}

el("approve-position").addEventListener("click", () => sendExperiment(
  isPrinter() ? "approve move" : "yes", isPrinter() ? "Approve move" : "Approve pulse"));
el("reject-position").addEventListener("click", () => sendExperiment(isPrinter() ? "cancel" : "no", "Cancel command"));
el("stop-run").addEventListener("click", () => sendExperiment("no", "Stop simulation"));
el("pump-off").addEventListener("click", stopManualPump);
el("start-live").addEventListener("click", () => sendExperiment("start demo", "Start live demo"));
el("live-confirmed").addEventListener("change", renderWorkspace);
el("chat-form").addEventListener("submit", event => {
  event.preventDefault();
  const text = chatInput.value.trim();
  if (sending || !text) return;
  chatInput.value = "";
  sendExperiment(text);
});

for (const starter of document.querySelectorAll("[data-start-layout]")) {
  starter.addEventListener("click", () => {
    simulationLayout.value = starter.dataset.startLayout;
    const label = simulationLayout.selectedOptions[0].dataset.label;
    sendExperiment("start demo", label);
  });
}
for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => {
    const label = button.dataset.command === "status" ? "Check status" : "Start demo";
    sendExperiment(button.dataset.command, label);
  });
}

experimentMode.addEventListener("change", () => {
  if (conversation.mode && conversation.mode !== experimentMode.value) newChat();
  if (experimentMode.value !== "live") {
    el("camera-panel").open = false;
  } else if (el("camera-resolution").value !== "calibrated") {
    el("camera-resolution").value = "calibrated";
    if (sides.some(live)) connect();
  }
  renderWorkspace();
  if (experimentMode.value === "live") openCameras();
});
el("open-cameras").addEventListener("click", openCameras);
el("theme-toggle").addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("labTheme", root.dataset.theme); } catch {}
  applyTheme();
});
el("language-toggle").addEventListener("click", () => {
  language = language === "en" ? "hy" : "en";
  try { localStorage.setItem("labLanguage", language); } catch {}
  applyLanguage();
});
el("mascot-trigger").addEventListener("click", () => setMascot(el("mascot-panel").hidden));
el("mascot-close").addEventListener("click", () => setMascot(false, true));
el("open-sidebar").addEventListener("click", () => setSidebar(true));
el("close-sidebar").addEventListener("click", () => setSidebar(false, true));
el("drawer-backdrop").addEventListener("click", () => setSidebar(false, true));
el("new-chat").addEventListener("click", newChat);
document.addEventListener("keydown", event => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    newChat();
  }
  if (event.key === "Escape") {
    if (!el("mascot-panel").hidden) setMascot(false, true);
    else if (!el("drawer-backdrop").hidden) setSidebar(false, true);
  }
});

applyLanguage();
fetch("/experiment/status").then(response => {
  if (!response.ok) throw new Error("Experiment service unavailable.");
  return response.json();
}).then(config => {
  serviceConfig = config;
  experimentMode.querySelector('[value="printer"]').disabled = !config.printer_available;
  experimentMode.querySelector('[value="live"]').disabled = !config.live_available;
  restoreRunMode();
  renderWorkspace();
}).catch(() => {
  serviceUnavailable = true;
  renderWorkspace();
});
