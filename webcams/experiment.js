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
  "All pumps off": "Անջատել բոլոր պոմպերը",
  "Pump controls": "Պոմպերի կառավարում",
  "Pump output": "Պոմպի ելք",
  "Pump 1 · D9": "Պոմպ 1 · D9",
  "Pump 2 · D10": "Պոմպ 2 · D10",
  "Pump 3 · D11": "Պոմպ 3 · D11",
  "Pump 4 · D12": "Պոմպ 4 · D12",
  "Position Raman probe": "Դիրքավորել Ռամանի զոնդը",
  "Manual on": "Միացնել ձեռքով",
  "Off": "Անջատել",
  "Read outputs": "Ստուգել ելքերը",
  "Pulse duration (seconds)": "Իմպուլսի տևողություն (վայրկյան)",
  "Preview pulse": "Նախադիտել իմպուլսը",
  "Approve pump 1 pulse": "Հաստատել պոմպ 1-ի իմպուլսը",
  "Approve pump 2 pulse": "Հաստատել պոմպ 2-ի իմպուլսը",
  "Approve pump 3 pulse": "Հաստատել պոմպ 3-ի իմպուլսը",
  "Approve pump 4 pulse": "Հաստատել պոմպ 4-ի իմպուլսը",
  "Cylinder pump": "Գլանի ցիկլի պոմպ",
  "The controller could not confirm the selected pump.": "Կառավարիչը չհաստատեց ընտրված պոմպը։",
  "Pump 1 · D9 is on": "Պոմպ 1 · D9 միացված է",
  "Pump 2 · D10 is on": "Պոմպ 2 · D10 միացված է",
  "Pump 3 · D11 is on": "Պոմպ 3 · D11 միացված է",
  "Pump 4 · D12 is on": "Պոմպ 4 · D12 միացված է",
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
  "Try detect object, move home, or status": "Փորձիր detect object, move home կամ status",
  "Chat with the lab assistant or enter a command": "Զրուցիր լաբի օգնականի հետ կամ մուտքագրիր հրաման",
  "Lab assistant": "Լաբի օգնական",
  "Conversation and activity": "Զրույց և քայլերի գրանցում",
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

Object.assign(armenian, {
  "Connect cameras": "Միացնել տեսախցիկները",
  "Refresh devices": "Թարմացնել սարքերի ցանկը",
  "Stop cameras": "Անջատել տեսախցիկները",
  "Camera resolution": "Տեսախցիկների լուծաչափը",
  "Full HD · 1920 × 1080 per camera": "Full HD · 1920 × 1080 յուրաքանչյուր տեսախցիկի համար",
  "Calibrated pair · 1024 × 576": "Չափաբերված զույգ · 1024 × 576",
  "Digital exposure · both cameras": "Թվային լուսակայում · երկու տեսախցիկների համար",
  "01 / Left view": "01 / Ձախ պատկեր",
  "02 / Right view": "02 / Աջ պատկեր",
  "Camera": "Տեսախցիկ",
  "Connect to find cameras": "Միացրու՝ տեսախցիկները գտնելու համար",
  "Waiting for left camera": "Սպասում ենք ձախ տեսախցիկին",
  "Waiting for right camera": "Սպասում ենք աջ տեսախցիկին",
  "Capture a pair": "Նկարել երկու պատկեր",
  "Save both current frames together or as individual PNGs.": "Պահպանիր երկու կադրերը միասին կամ առանձին PNG ֆայլերով։",
  "Browser captures are approximate in time. Hardware synchronization requires camera support.": "Կադրերի պահերը մոտավոր են։ Ճշգրիտ համաժամացման համար անհրաժեշտ է տեսախցիկների սարքային աջակցություն։",
  "Capture pair ↗": "Նկարել զույգը ↗",
  "Connect to allow camera access, then choose two different devices.": "Միացրու տեսախցիկները, թույլատրիր հասանելիությունը և ընտրիր երկու տարբեր սարքեր։",
  "Offline": "Անջատված է",
  "Cameras stopped.": "Տեսախցիկներն անջատված են։",
  "Pair captured.": "Զույգը նկարահանված է։",
  "Allow camera access when your browser asks.": "Թույլատրիր տեսախցիկների օգտագործումը, երբ դիտարկիչը հարցնի։",
  "Both cameras are live.": "Երկու տեսախցիկներն էլ միացված են։",
  "Only one camera is available. Connect a second webcam for paired capture.": "Հասանելի է մեկ տեսախցիկ։ Զույգ նկարելու համար միացրու երկրորդը։",
  "Applying the lab exposure preset…": "Կիրառվում է լաբորատորիայի լուսակայման կարգավորումը…",
  "Lab exposure preset applied.": "Լուսակայման կարգավորումը կիրառվել է։",
  "Lab exposure preset unavailable. See the server terminal for details.": "Լուսակայման կարգավորումը հասանելի չէ։ Մանրամասները տես սերվերի տերմինալում։",
  "Device list refreshed. Connect cameras to apply the selections.": "Սարքերի ցանկը թարմացվել է։ Ընտրված տեսախցիկներն օգտագործելու համար սեղմիր միացման կոճակը։",
  "Devices changed. Refresh devices and connect cameras again.": "Սարքերը փոխվել են։ Թարմացրու ցանկը և նորից միացրու տեսախցիկները։",
  "Printer session": "Տպիչի զրույց", "Lab session": "Լաբորատոր զրույց", "You": "Դու",
  "Delete chat": "Ջնջել զրույցը", "Delete this chat?": "Ջնջե՞լ այս զրույցը։",
  "Any pending approval in this chat will be cancelled.": "Այս զրույցի սպասող հաստատումը կչեղարկվի։",
  "Retry chat reply": "Կրկին ստանալ զրույցի պատասխանը",
  "Device activity": "Սարքերի գրանցումներ", "Capture pair": "Նկարել զույգը",
  "The page reloaded before the reply arrived.": "Էջը վերաբեռնվեց նախքան պատասխանի ստացումը։",
  "Review device status before submitting another command.": "Ստուգիր սարքի վիճակը՝ նոր հրաման տալուց առաջ։",
  "Cancel": "Չեղարկել", "Delete failed": "Չհաջողվեց ջնջել",
  "Pending approval": "Սպասում է հաստատման",
  "V1 and V2 support pump off and pulses of 0.1–2 seconds. Manual pump on requires V2 and stops when keepalive is lost.": "V1 և V2 տարբերակները կատարում են pump off և 0.1–2 վ տևողությամբ իմպուլսներ։ Ձեռքով pump on-ը հասանելի է V2-ում և անջատվում է կապի կորստի դեպքում։",
  "I verified the calibration order. The probe is on the right in the first view and on the left in the second.": "Ստուգել եմ տեսախցիկների հերթականությունը․ առաջին պատկերում զոնդը աջ կողմում է, երկրորդում՝ ձախ։",
  "Chat storage is unavailable. Changes are visible in this tab.": "Զրույցի հիշողությունն անհասանելի է։ Փոփոխությունները տեսանելի են այս ներդիրում։",
  "Read pump firmware": "Ստուգել պոմպի տարբերակը",
  "Run cylinder loop": "Գործարկել գլանի ցիկլը",
  "Original-bed cylinder loop · Pump 1 (D9)": "Գլանի ցիկլ նախկին հարթակում · պոմպ 1 (D9)",
  "Cylinder run · pump pulse": "Գլանի ցիկլ · պոմպի իմպուլս",
  "Choose the nozzle Z, pump and pulse duration": "Նշիր ծայրափողի Z-ը, պոմպը և իմպուլսի տևողությունը",
  "Pump pulse duration (seconds)": "Պոմպի իմպուլսի տևողություն (վայրկյան)",
  "Preview approach and pulse": "Նախադիտել մոտեցումն ու իմպուլսը",
  "Review the approach": "Ստուգիր մոտեցման ուղին",
  "Move to target with pump off": "Մոտենալ թիրախին անջատված պոմպով",
  "Confirm the pump pulse at the target": "Հաստատիր պոմպի իմպուլսը թիրախի մոտ",
  "Planned pulse": "Նախատեսված իմպուլս",
  "The pump waits for a separate approval at the target.": "Թիրախի մոտ պոմպի գործարկումը պահանջում է առանձին հաստատում։",
  "I see the outlet of pump 1 (D9) aligned with an open receiver or catch cup.": "Տեսնում եմ, որ պոմպ 1-ի (D9) ելքը բաց անոթի կամ հավաքող բաժակի վերևում է։",
  "I see the outlet of pump 2 (D10) aligned with an open receiver or catch cup.": "Տեսնում եմ, որ պոմպ 2-ի (D10) ելքը բաց անոթի կամ հավաքող բաժակի վերևում է։",
  "Pulse once and return home": "Մեկ իմպուլս տալ և վերադառնալ սկզբնական դիրք",
  "Return without pulse": "Վերադառնալ առանց իմպուլսի",
  "Use Return without pulse to lift and go home.": "Բարձրանալու և սկզբնական դիրք վերադառնալու համար ընտրիր «Վերադառնալ առանց իմպուլսի»։",
  "The pulse is unavailable. Lift and return home.": "Իմպուլսն անհասանելի է։ Բարձրացրու ծայրափողը և վերադարձիր սկզբնական դիրք։",
  "Check the cylinder run status before continuing.": "Շարունակելուց առաջ ստուգիր գլանի ցիկլի վիճակը։",
  "Check cylinder run status": "Ստուգել գլանի ցիկլի վիճակը",
  "The printer reports this cylinder run completed.": "Տպիչը հայտնում է, որ գլանի ցիկլն ավարտվել է։",
  "No pump run is active in this chat.": "Այս զրույցում պոմպով ակտիվ ցիկլ չկա։",
  "The cylinder run stopped. Check the printer position and pump output.": "Գլանի ցիկլը կանգ է առել։ Ստուգիր տպիչի դիրքն ու պոմպի վիճակը։",
  "Cancel cylinder run": "Չեղարկել գլանի ցիկլը",
  "Cancel this run and take a fresh pair.": "Չեղարկիր ցիկլը և նոր զույգ պատկեր ստացիր։",
  "Cylinder dry run · pump off": "Գլանի փորձարկում · պոմպն անջատված",
  "Review the camera-position move": "Ստուգիր նկարահանման դիրք գնալու ուղին",
  "Capture the cylinder": "Նկարել գլանը",
  "Choose the nozzle Z": "Նշիր ծայրափողի Z-ը",
  "Review the pump-off dry run": "Ստուգիր անջատված պոմպով փորձարկման ուղին",
  "Enter the printer height you verified above this cap.": "Մուտքագրիր կափարիչի վերևում ստուգածդ բարձրությունը՝ տպիչի կոորդինատներով։",
  "Absolute printer Z (mm)": "Տպիչի բացարձակ Z (մմ)",
  "Preview dry run": "Նախադիտել փորձարկումը",
  "I verified clearance for the nozzle and tubing along this route at printer Z": "Ստուգել եմ, որ ծայրափողի և խողովակի ուղին ազատ է նաև տպիչի այս Z դիրքում՝",
  "I checked that the lift and travel path to the camera position are clear.": "Ստուգել եմ, որ բարձրացման և նկարահանման դիրք գնալու ուղին ազատ է։",
  "Run with pump off": "Գործարկել անջատված պոմպով",
  "Move to camera position": "Տեղափոխել նկարահանման դիրք",
  "Cap center": "Կափարիչի կենտրոն",
  "Marked top above the paper": "Նշված գագաթի բարձրությունը թղթից",
  "The black dot could not be matched in both views.": "Երկու պատկերներում չհաջողվեց նույնականացնել սև կետը։",
  "Estimated dome height above the paper": "Կափարիչի գագաթի գնահատված բարձրությունը թղթից",
  "The printer measures Z from its own zero.": "Տպիչը Z-ը չափում է իր զրոյական դիրքից։",
  "Cancel dry run": "Չեղարկել փորձարկումը",
  "Cancel this dry run and take a fresh pair.": "Չեղարկիր այս փորձարկումը և նոր զույգ պատկեր ստացիր։",
  "Return to the capture chat and capture again.": "Վերադարձիր նկարահանման զրույց և կրկին նկարիր։",
  "The original camera frames are unavailable.": "Տեսախցիկների բնօրինակ պատկերներն անհասանելի են։",
  "Preview approach to cylinder": "Դիտել գլանին մոտենալու ուղին",
  "The capture for this loop is no longer current. Cancel this run and take a fresh pair.": "Այս ցիկլի նկարահանումն այլևս ընթացիկ չէ։ Չեղարկիր ցիկլը և նկարիր նոր զույգ։",
  "Review approach to cylinder": "Ստուգիր գլանին մոտենալու ուղին",
  "Review pump pulse": "Ստուգիր պոմպի իմպուլսը",
  "Review return home": "Ստուգիր սկզբնական դիրքին վերադառնալու ուղին",
  "I verified that the pump outlet is at the calibrated nozzle tip.": "Ստուգել եմ, որ պոմպի ելքը գտնվում է չափաբերված գլխիկի ծայրին։",
  "I verified that the outlet is over an open receiver and a 0.5-second pulse is appropriate.": "Ստուգել եմ, որ ելքը բաց անոթի վերևում է, և 0.5 վայրկյան տևողությամբ իմպուլսը հարմար է։",
  "Review or cancel the pending action before starting another loop.": "Նոր ցիկլ սկսելուց առաջ հաստատիր կամ չեղարկիր սպասող գործողությունը։",
  "Detect the cylinder in a fresh pair to measure its printer XYZ.": "Գտիր գլանը նոր զույգ նկարներում՝ տպիչի XYZ կոորդինատները չափելու համար։",
  "Loop stopped before the approach preview.": "Ցիկլը կանգ է առել մինչև մոտեցման ուղու նախադիտումը։",
  "Return to the capture chat to preview the approach.": "Մոտեցման ուղին տեսնելու համար վերադարձիր նկարահանման զրույց։"
});

let language = "en";
try { language = localStorage.getItem("labLanguage") === "hy" ? "hy" : "en"; } catch {}
const translate = text => language === "hy" ? (armenian[text] || text) : text;
let historyEntries = [];
let conversation = ChatHistory.create("simulation");
let serviceConfig;
let serviceUnavailable = false;
let pumpToken = null;
let manualPumpChannel = null;
let pumpNeedsOff = false;
let pumpOffTurn = null;
let pumpEpoch = 0;
const requests = new Map();
const deleting = new Set();

function notice(text) {
  el("workspace-notice").textContent = text;
  el("workspace-notice").hidden = !text;
}
function storageWarning() {
  notice(translate("Chat storage is unavailable. Changes are visible in this tab."));
}
try {
  const saved = ChatHistory.load(localStorage, sessionStorage);
  historyEntries = saved.entries;
  conversation = saved.active || ChatHistory.create(sessionStorage.getItem("ramman.mode.v2") || "simulation");
  experimentMode.value = conversation.mode;
} catch { storageWarning(); }

const isSimulation = () => experimentMode.value === "simulation";
const isPrinter = () => experimentMode.value === "printer";
const isAwaiting = () => conversation.phase === "awaiting";
const simulationOnly = () => Boolean(serviceConfig?.simulation_only);
const isSending = (thread = conversation) => requests.has(thread.id) || deleting.has(thread.id);

function saveThread(thread) {
  if (!historyEntries.includes(thread)) return;
  try { ChatHistory.save(localStorage, thread); } catch { storageWarning(); }
}
function rememberActive() {
  try {
    sessionStorage.setItem(ChatHistory.activeKey, conversation.turns.length ? conversation.id : "");
    sessionStorage.setItem("ramman.mode.v2", conversation.mode);
  } catch { storageWarning(); }
}

function node(tag, className, text) {
  const result = document.createElement(tag);
  if (className) result.className = className;
  if (text !== undefined) result.textContent = text;
  return result;
}
function control(label, handler, className = "button secondary") {
  const result = node("button", className, translate(label));
  result.type = "button";
  result.addEventListener("click", handler);
  return result;
}
function icon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const result = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  result.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + name);
  result.append(use);
  return result;
}
function bottom() { main.scrollTop = main.scrollHeight; }

function selectThread(thread) {
  conversation = thread;
  experimentMode.value = thread.mode;
  chatInput.value = "";
  el("live-confirmed").checked = false;
  el("camera-panel").open = false;
  setSidebar(false);
  rememberActive();
  renderWorkspace();
  bottom();
}

function renderHistory() {
  el("history-empty").hidden = historyEntries.length > 0;
  el("history").replaceChildren(...historyEntries.map(entry => {
    const row = node("div", "history-row");
    const button = control("", () => selectThread(entry), "history-item");
    button.disabled = deleting.has(entry.id);
    button.setAttribute("aria-current", String(entry === conversation));
    button.append(icon("chat"), node("span", "", translate(entry.title)));
    if (entry.phase === "awaiting") {
      const indicator = node("span", "pending-marker", "●");
      indicator.title = translate("Pending approval");
      indicator.setAttribute("aria-label", translate("Pending approval"));
      button.append(indicator);
    }
    const remove = control("", () => deleteThread(entry), "history-delete icon-button");
    remove.setAttribute("aria-label", translate("Delete chat") + " · " + translate(entry.title));
    remove.title = translate("Delete chat");
    remove.disabled = deleting.has(entry.id) || Boolean(entry.pumpDecisionPending) || entry.dry?.stage === "at_target";
    remove.append(icon("trash"));
    row.append(button, remove);
    return row;
  }));
}

async function deleteThread(thread) {
  if (deleting.has(thread.id)) return;
  const prompt = translate("Delete this chat?") + " " + translate(thread.title) + "\n" +
    translate("Any pending approval in this chat will be cancelled.");
  if (!window.confirm(prompt)) return;
  deleting.add(thread.id);
  renderWorkspace();
  try {
    // A preview may have reached the server before its reply reached this tab.
    // Resolve any in-flight submission, then cancel its server-side owner.
    await requests.get(thread.id)?.done;
    await postExperiment("/experiment/delete-thread", {thread_id: thread.id, run_id: thread.runId, mode: thread.mode});
    await deleteStereoCaptures(thread.id);
    const next = ChatHistory.remove(localStorage, historyEntries, thread);
    if (conversation === thread) selectThread(next || ChatHistory.create(thread.mode));
  } catch (error) {
    notice(translate("Delete failed") + " · " + error.message);
  } finally {
    deleting.delete(thread.id);
    renderWorkspace();
  }
}

function measurementTable(measurement) {
  const card = node("section", "card");
  card.append(node("h3", "card-heading", translate("Vessels by measured height")));
  const body = node("div", "card-body measurement-body");
  const table = node("table");
  const head = table.createTHead().insertRow();
  for (const label of ["Vessel", "Height (mm)", "X (mm)", "Y (mm)"]) {
    const cell = node("th", "", translate(label));
    cell.scope = "col";
    head.append(cell);
  }
  const rows = table.createTBody();
  const sorted = [...measurement.vessels].sort((a, b) => a.height_mm - b.height_mm);
  for (const vessel of sorted) {
    const row = rows.insertRow();
    const name = node("th", "", vessel.id);
    name.scope = "row";
    if (vessel.id === measurement.selected_vessel) {
      name.append(node("span", "vessel-tag", translate("Selected")));
      row.className = "selected";
    }
    row.append(name);
    for (const value of [vessel.height_mm, vessel.x_mm, vessel.y_mm]) row.insertCell().textContent = value;
  }
  body.append(table);
  card.append(body);
  return card;
}

function approvalCard(thread) {
  const printer = thread.mode === "printer";
  const card = node("section", "card");
  card.id = "position-check";
  if (thread.pulseChannel) {
    const label = "Approve pump " + thread.pulseChannel + " pulse";
    const heading = node("h3", "card-heading", translate(pumpChannelLabel(thread.pulseChannel)) + " · " + thread.manualPulseSeconds + " s");
    const actions = node("div", "card-body actions");
    const approve = control(label, () => sendExperiment(label.toLowerCase(), label), "button primary");
    const cancel = control("Cancel", () => sendExperiment("cancel", "Cancel"));
    approve.disabled = cancel.disabled = isSending(thread);
    actions.append(approve, cancel);
    card.append(heading, actions);
    return card;
  }
  const stage = thread.loopStage;
  const loopHeadings = {approach: "Review approach to cylinder", pulse: "Review pump pulse", home: "Review return home"};
  const heading = node("h3", "card-heading", translate(loopHeadings[stage] || (printer ? "Review the move" : "Review the head position")));
  heading.append(node("span", "card-meta", translate("Approval required")));
  const body = node("div", "card-body");
  if (stage !== "pulse") body.append(node("p", "", translate(printer ? "Confirm only after checking that the full path is clear."
    : thread.mode === "simulation" ? "Approve one simulated 0.5-second pump pulse." : "Confirm the head position to run one water pulse.")));
  const stale = stage && (!thread.loopCaptureId || currentStereo(thread.id)?.id !== thread.loopCaptureId);
  if (stale) body.append(node("p", "response-error", translate("The capture for this loop is no longer current. Cancel this run and take a fresh pair.")));
  let check;
  if (!stale && (stage === "approach" || stage === "pulse")) {
    check = document.createElement("input");
    check.type = "checkbox";
    const label = node("label", "check-label");
    label.append(check, node("span", "", translate(stage === "approach"
      ? "I verified that the pump outlet is at the calibrated nozzle tip."
      : "I verified that the outlet is over an open receiver and a 0.5-second pulse is appropriate.")));
    body.append(label);
  }
  const actions = node("div", "actions");
  const approveLabel = printer && stage !== "pulse" ? "Approve move" : "Approve pulse";
  const approveCommand = stage === "pulse" ? "approve loop pulse" : approveLabel.toLowerCase();
  const approve = control(approveLabel, () => {
    const evidence = {};
    if (check) {
      if (!check.checked) return;
      evidence[stage === "pulse" ? "open_receiver_aligned" : "outlet_at_nozzle_tip"] = true;
    }
    sendExperiment(approveCommand, approveLabel, null, evidence);
  }, "button primary");
  approve.id = "approve-position";
  const cancel = control("Cancel", () => sendExperiment(printer ? "cancel" : "no", "Cancel command"));
  cancel.id = "reject-position";
  cancel.disabled = isSending(thread);
  approve.disabled = cancel.disabled || Boolean(check) || Boolean(stale);
  if (check) check.onchange = () => { approve.disabled = isSending(thread) || !check.checked; };
  actions.append(approve, cancel);
  body.append(actions);
  card.append(heading, body);
  return card;
}

function renderTurn(thread, turn) {
  const section = node("article", "chat-turn");
  if (turn.label) section.append(node("p", "user-message", translate(turn.label)));
  const response = node("div", "assistant-turn");
  const avatar = node("span", "assistant-avatar");
  avatar.append(icon("optic"));
  response.append(avatar, node("strong", "assistant-name", "Lab Agents"));
  let log;
  turn.messages.forEach((message, index) => {
    if (index === turn.messages.length - 1 || message.role === "Lab assistant" || message.role === "Camera") {
      log = null;
      const motion = thread.approvalTurnId === turn.id && thread.dry?.motion;
      const text = motion && message.text.endsWith(motion) ? message.text.slice(0, -motion.length).trimEnd() : message.text;
      if (text) response.append(node("p", "response-text", translate(text)));
    } else {
      if (!log) {
        log = node("details", "activity-trace");
        log.append(node("summary", "", translate("Device activity")));
        response.append(log);
      }
      const line = node("div", "chat-line");
      line.append(node("strong", "", translate(message.role)), node("p", "", translate(message.text)));
      log.append(line);
    }
  });
  if (turn.observedAt) {
    const observed = new Date(turn.observedAt);
    if (Number.isFinite(observed.getTime())) {
      const readingTime = node("time", "card-meta");
      readingTime.dateTime = turn.observedAt;
      const when = observed.toLocaleString(language === "hy" ? "hy-AM" : "en", {dateStyle: "medium", timeStyle: "medium"});
      readingTime.textContent = (language === "hy" ? "Չափման ժամանակը՝ " : "Read at ") + when;
      response.append(readingTime);
    }
  }
  if (turn.capture) {
    response.append(renderStereoCapture(turn.capture, {threadId: thread.id, onPick: () => saveThread(thread),
      onChange: () => { saveThread(thread); if (conversation === thread) renderWorkspace(); },
      measure: () => sendExperiment("measure selected point"),
      analyze: () => sendExperiment("analyze captured pair")}));
    if (thread.mode === "printer" && currentStereo(thread.id) === turn.capture && turn.capture.cylinderPoint && !isAwaiting()) {
      const approach = control("Preview approach to cylinder", () => sendExperiment("move to it", "Preview approach to cylinder"));
      approach.disabled = isSending(thread);
      response.append(approach);
    }
  }
  if (turn.simulation?.vessels?.length) response.append(measurementTable(turn.simulation));
  if (thread.pumpDecisionPending === turn.id && !isSending(thread)) {
    response.append(control("Check cylinder run status", () => sendExperiment("cylinder run status", "Check cylinder run status")));
  } else if (!thread.pumpDecisionPending && thread.approvalTurnId === turn.id && thread.phase === "awaiting") {
    response.append(thread.dry ? dryApprovalCard(thread) : approvalCard(thread));
  }
  if (turn.status === "pending") {
    if (requests.get(thread.id)?.turn === turn || pumpOffTurn === turn) {
      response.append(node("p", "pending-response", translate("Working…")));
    } else {
      response.append(node("p", "response-error", translate("The page reloaded before the reply arrived.")));
      if (isDeviceCommand(turn.command)) response.append(node("p", "response-text", translate("Review device status before submitting another command.")));
    }
  }
  if (turn.error) response.append(node("p", "response-error", turn.error));
  if (turn.retryable || (turn.status === "pending" && requests.get(thread.id)?.turn !== turn && pumpOffTurn !== turn && !isDeviceCommand(turn.command))) {
    const retry = control("Retry chat reply", () => sendExperiment(turn.command, turn.label, turn));
    retry.disabled = isSending(thread);
    response.append(retry);
  }
  section.append(response);
  return section;
}

function renderWorkspace() {
  const sending = isSending();
  const awaiting = isAwaiting();
  const simulation = isSimulation();
  const printer = isPrinter();
  const hasConversation = conversation.turns.length > 0;
  el("simulated-starters").hidden = !simulation;
  el("live-controls").hidden = experimentMode.value !== "live" || !serviceConfig?.live_available || (hasConversation && awaiting);
  el("printer-controls").hidden = !printer || hasConversation;
  el("dry-shortcut").hidden = !printer || !hasConversation;
  el("pulse-shortcut").hidden = !printer || !hasConversation;
  el("raman-shortcut").hidden = !printer || !hasConversation;
  el("camera-panel").hidden = simulationOnly() || (!el("camera-panel").open && experimentMode.value !== "live");
  el("empty-state").hidden = hasConversation || !simulation;
  el("conversation").hidden = !hasConversation;
  el("mode-text").textContent = translate(printer ? "Printer control" : simulation ? "Synthetic simulation" : "Live hardware");
  el("composer-hint").textContent = translate(serviceConfig?.assistant_engine ? "Chat with the lab assistant or enter a command"
    : printer ? "Try detect object, move home, or status" : "Try start demo or status");
  el("assistant-description").textContent = translate(printer
    ? "Enter move X Y Z [SPEED] to review a path. Use mm for position and mm/s for speed."
    : "Start the water demo or check the run from here.");
  el("assistant-start").hidden = printer;
  el("experiment-records").hidden = printer;
  el("composer-reminder").textContent = translate(printer ? "Review the path before moving." : "Review the head position before pumping.");
  el("stop-run").hidden = !simulation;
  el("stop-run").disabled = !awaiting || sending;
  el("stop-run").setAttribute("aria-label", translate("Stop simulation"));
  el("pump-off").setAttribute("aria-label", translate("All pumps off"));
  el("pump-controls").hidden = !printer;
  el("manual-pump-on").disabled = el("manual-pulse-preview").disabled = sending || awaiting;
  el("manual-pump-off").disabled = sending;
  el("send").disabled = sending;
  el("pump-off").hidden = !(pumpNeedsOff || printer);
  el("start-live").disabled = sending || awaiting || !el("live-confirmed").checked;
  simulationLayout.disabled = sending || awaiting;
  el("simulation-controls").hidden = !simulation;
  el("mode-setting").hidden = simulationOnly();
  el("open-cameras").hidden = simulationOnly() || !serviceConfig;
  el("experiment-engine").textContent = serviceConfig
    ? (serviceConfig.assistant_engine ? translate("Lab assistant") + " · " + serviceConfig.assistant_engine
      : simulation ? translate("Scientist") + " · " + serviceConfig.scientist_engine
      : (!printer && serviceConfig.groq_model ? "Groq · " + serviceConfig.groq_model : translate("Local command mode")))
    : "";
  const availability = serviceUnavailable ? translate("Experiment service unavailable.") :
    (!printer && !simulationOnly() && !serviceConfig?.live_available ? serviceConfig?.reason : "");
  el("experiment-availability").hidden = !availability;
  el("experiment-availability").textContent = availability || "";
  for (const button of document.querySelectorAll("[data-start-layout], [data-command]")) {
    button.disabled = sending || (awaiting && (button.dataset.startLayout ||
      ["start demo", "start cylinder dry run", "start cylinder pump run", "start raman positioning"].includes(button.dataset.command)));
  }
  chatLog.replaceChildren(...conversation.turns.map(turn => renderTurn(conversation, turn)));
  renderHistory();
}

function applyLanguage() {
  root.lang = language;
  for (const element of document.querySelectorAll("[data-label]")) {
    element.textContent = [element.dataset.label, element.dataset.detail].filter(Boolean).map(translate).join(" ");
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

function frameBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(new Error("Could not read the captured frame."));
    reader.readAsDataURL(blob);
  });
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
    return png(canvas).then(frameBase64);
  });
  return Promise.all(frames);
}

async function postExperiment(path, request) {
  const response = await fetch(path, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(request)
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Experiment request failed.");
    error.retryable = result.retryable === true;
    throw error;
  }
  return result;
}

function pumpDisplay(token, message = "", needsOff = false, channel = 1) {
  pumpToken = token;
  manualPumpChannel = token ? channel : null;
  pumpNeedsOff = Boolean(token || needsOff);
  el("pump-off").hidden = !(pumpNeedsOff || isPrinter());
  el("pump-status").hidden = !(token || message);
  el("pump-status").textContent = translate(token ? pumpChannelLabel(channel) + " is on" : message);
  if (token) setTimeout(() => pumpHeartbeat(token), 500);
}
async function pumpHeartbeat(token) {
  if (pumpToken !== token) return;
  try {
    const result = await postExperiment("/experiment/pump-keepalive", {token});
    if (pumpToken !== token) return;
    if (result.active) {
      setTimeout(() => pumpHeartbeat(token), 500);
      return;
    }
  } catch {}
  if (pumpToken === token) pumpDisplay(null, "Pump connection lost. Use pump off to confirm the output state.", true);
}
async function stopManualPump() {
  if (pumpOffTurn) return;
  withdrawPumpPreviews();
  const thread = conversation;
  const turn = ChatHistory.createTurn("pump off", "All pumps off");
  registerThread(thread, turn);
  pumpOffTurn = turn;
  ++pumpEpoch;
  pumpDisplay(null, "Working…", true);
  saveThread(thread);
  renderWorkspace();
  bottom();
  try {
    const result = await postExperiment("/experiment/chat", {text: "pump off", mode: "printer", thread_id: thread.id});
    turn.messages = result.messages;
    turn.status = "done";
    pumpDisplay(null, result.messages.at(-1).text, result.phase === "failed");
  } catch (error) {
    turn.error = error.message;
    turn.status = "failed";
    pumpDisplay(null, error.message, true);
  } finally {
    pumpOffTurn = null;
    saveThread(thread);
    if (thread === conversation) renderWorkspace();
  }
}

function withdrawPumpPreviews(channel) {
  if (!channel) withdrawParkedPulse();
  for (const thread of historyEntries) {
    if (thread.pulseChannel && (!channel || thread.pulseChannel === channel)) {
      thread.pulseChannel = null;
      thread.approvalTurnId = null;
      thread.phase = "cancelled";
      saveThread(thread);
    }
  }
}

const cameraActions = new Set(["camera", "connect cameras", "capture pair", "detect object", "measure point", "analyze captured pair"]);
function localCameraAction(text) {
  const clean = text.trim().toLowerCase().replace(/\s+/g, " ");
  if (cameraActions.has(clean)) return clean;
  if (clean === "measure selected point") return "measure point";
  if (["detect the object", "find object", "find the object"].includes(clean)) return "detect object";
  return null;
}
function loopCommand(text) {
  const phrase = text.trim().toLowerCase().replace(/\s+/g, " ").replace(/[.!։]$/, "");
  if (["run cylinder loop", "start cylinder loop", "գործարկել գլանի ցիկլը", "սկսել գլանի ցիկլը"].includes(phrase)) return "run cylinder loop";
  if (["move to it", "move to the cap", "մոտեցիր գլանին", "մոտեցիր կափարիչին"].includes(phrase)) return "move to it";
  return null;
}
function isDeviceCommand(text) {
  return Boolean(dryCommand(text.trim().toLowerCase()) || loopCommand(text)) || /^(?:pump|move|preview|approve|cancel|yes|no|start|run demo|status|position|camera|capture|detect|measure|analyze|connect cameras)\b/i.test(text);
}

function registerThread(thread, turn) {
  if (!thread.turns.length) {
    thread.title = ChatHistory.titleFor(turn.label, thread.mode);
    historyEntries.unshift(thread);
  }
  thread.turns.push(turn);
  if (conversation === thread) rememberActive();
}

async function cameraReply(action, thread, turn) {
  if (!cameraActions.has(action)) throw new Error("Unknown camera action.");
  if (deleting.has(thread.id) || conversation !== thread) throw new Error("Return to the originating chat and submit the camera request again.");
  if (action === "camera" || action === "connect cameras") openCameras();
  const message = await runStereoAction(action, {
    threadId: thread.id,
    attach: capture => {
      turn.capture = capture;
      saveThread(thread);
      if (conversation === thread) { renderWorkspace(); bottom(); }
    },
    onChange: () => {
      saveThread(thread);
      if (conversation === thread) renderWorkspace();
    }
  });
  turn.messages = [{role: "Camera", text: message}];
}

async function performTurn(thread, turn, chatOnly, approvalEvidence) {
  const mode = thread.mode;
  const text = turn.command;
  const activationEpoch = pumpEpoch;
  const normalized = text.trim().toLowerCase().replace(/\s+/g, " ");
  const dry = !chatOnly && mode === "printer" && dryCommand(normalized, thread);
  try {
    const camera = !chatOnly && (mode === "printer" || mode === "live" || (!simulationOnly() && normalized === "capture pair"))
      && localCameraAction(text);
    if (dry) {
      await performDryTurn(dry, thread, turn, approvalEvidence);
    } else if (camera) {
      await cameraReply(camera, thread, turn);
    } else {
      const loop = !chatOnly && mode === "printer" && loopCommand(text);
      if (loop) {
        if (thread.phase === "awaiting") throw new Error(translate("Review or cancel the pending action before starting another loop."));
        if (loop === "run cylinder loop") await cameraReply("detect object", thread, turn);
        if (conversation !== thread || deleting.has(thread.id)) throw new Error(translate("Return to the capture chat to preview the approach."));
        const capture = currentStereo(thread.id);
        if (!capture?.cylinderPoint || !capture.verified || capture.poseError) {
          const reason = capture?.poseError || capture?.referenceNote || "";
          throw new Error(loop === "run cylinder loop" ? translate("Loop stopped before the approach preview.")
            : [translate("Detect the cylinder in a fresh pair to measure its printer XYZ."), reason].filter(Boolean).join(" "));
        }
      }
      const request = {text: loop || text, mode, run_id: thread.runId, thread_id: thread.id,
        history: ChatHistory.context(thread, turn), language, has_selection: hasStereoSelection(thread.id), ...approvalEvidence};
      if (chatOnly) request.chat_only = true;
      if (mode === "printer" && (loop || /^move to point\b/.test(normalized) ||
          ["approve move", "approve loop pulse"].includes(normalized))) {
        Object.assign(request, stereoMoveContext(thread.id));
      }
      if (mode === "simulation") request.layout = simulationLayout.value;
      if (!chatOnly && mode === "live" && startCommands.includes(normalized)) {
        if (!el("live-confirmed").checked) throw new Error("Check the live setup before starting.");
        request.verified_setup = true;
        el("live-confirmed").checked = false;
        request.frames = await demoFrames();
      }
      if (!chatOnly && mode === "printer" && normalized === "pump off") {
        withdrawPumpPreviews();
        ++pumpEpoch;
        pumpDisplay(null, "Working…", true);
      }
      const result = await postExperiment("/experiment/chat", request);
      if (result.client_action) {
        if (chatOnly) throw new Error("A chat retry can only return a text reply.");
        await cameraReply(result.client_action, thread, turn);
      } else {
        turn.messages.push(...(result.messages || []));
        if (result.observed_at) turn.observedAt = result.observed_at;
        if (result.pump_token && activationEpoch === pumpEpoch) pumpDisplay(result.pump_token, "", false, result.manual_channel || 1);
        if (!chatOnly && normalized === "pump off") pumpDisplay(null, turn.messages.at(-1)?.text, result.phase === "failed");
        if (!chatOnly && /^pump [1-4] off$/.test(normalized)) {
          const channel = Number(normalized.split(" ")[1]);
          withdrawPumpPreviews(channel);
          if (manualPumpChannel === channel) pumpDisplay(null, turn.messages.at(-1)?.text);
        }
        // A plain assistant reply has no run. It cannot clear, create or move an approval.
        if (result.run_id) {
          const newRun = result.run_id !== thread.runId;
          thread.runId = result.run_id;
          thread.phase = result.phase;
          thread.pulseChannel = result.phase === "awaiting" ? (result.pump_channel || null) : null;
          thread.manualPulseSeconds = result.pulse_seconds;
          if (newRun || result.phase !== "awaiting") thread.dry = null;
          thread.loopStage = result.phase === "awaiting" ? (result.loop_stage || (newRun ? null : thread.loopStage)) : null;
          if (thread.loopStage && newRun) thread.loopCaptureId = request.capture_id;
          if (!thread.loopStage) thread.loopCaptureId = null;
          if (result.phase === "awaiting" && (!thread.approvalTurnId || newRun)) {
            thread.approvalTurnId = turn.id;
            turn.preview = true;
          } else if (result.phase !== "awaiting") {
            thread.approvalTurnId = null;
          }
          if (result.simulation && (newRun || startCommands.includes(normalized))) turn.simulation = result.simulation;
        }
      }
    }
    turn.status = "done";
  } catch (error) {
    turn.error = error.message;
    turn.status = "failed";
    turn.retryable = !dry && (error.retryable === true || (error.retryable === undefined && !turn.capture && !isDeviceCommand(text)));
    if (/^(?:There is no matching |No matching active dry run )/.test(error.message) &&
        (dry || /^approve pump [1-4] pulse$/.test(normalized) || ["cancel", "approve move", "approve loop pulse", "yes", "no"].includes(normalized))) {
      thread.approvalTurnId = null;
      thread.phase = "idle";
      thread.dry = null;
      thread.pulseChannel = null;
    }
  } finally {
    requests.delete(thread.id);
    saveThread(thread);
    if (conversation === thread) { renderWorkspace(); bottom(); }
    else renderHistory();
  }
}

function sendExperiment(text, label = text, retryTurn = null, approvalEvidence = {}) {
  if (!text || isSending()) return;
  const thread = conversation;
  const turn = retryTurn || ChatHistory.createTurn(text, label);
  if (!retryTurn) registerThread(thread, turn);
  else {
    turn.status = "pending";
    turn.retryable = false;
    delete turn.error;
  }
  saveThread(thread);
  const pending = {turn};
  requests.set(thread.id, pending);
  setMascot(false);
  el("camera-panel").open = false;
  renderWorkspace();
  bottom();
  pending.done = performTurn(thread, turn, Boolean(retryTurn), approvalEvidence);
  return pending.done;
}

function newChat() {
  selectThread(ChatHistory.create(experimentMode.value));
  chatInput.focus();
}

window.addEventListener("stereo-state-change", renderWorkspace);
window.addEventListener("storage", event => {
  if (event.storageArea !== localStorage || !event.key?.startsWith(ChatHistory.deletedPrefix) || !event.newValue) return;
  const id = event.key.slice(ChatHistory.deletedPrefix.length);
  const thread = historyEntries.find(entry => entry.id === id);
  if (!thread) return;
  const next = ChatHistory.remove(localStorage, historyEntries, thread);
  if (thread === conversation) selectThread(next || ChatHistory.create(thread.mode));
  else renderHistory();
  // Another tab may still be encoding this thread's original frames.
  Promise.resolve(requests.get(id)?.done).then(() => deleteStereoCaptures(id)).catch(error => notice(error.message));
});
el("stop-run").addEventListener("click", () => sendExperiment("no", "Stop simulation"));
el("pump-off").addEventListener("click", stopManualPump);
el("manual-pump-on").addEventListener("click", () => sendExperiment("pump " + el("pump-channel").value + " on"));
el("manual-pump-off").addEventListener("click", () => sendExperiment("pump " + el("pump-channel").value + " off"));
el("manual-pulse-preview").addEventListener("click", () => {
  const duration = el("manual-pulse-seconds");
  if (duration.reportValidity()) sendExperiment("pump " + el("pump-channel").value + " pulse " + duration.value);
});
el("capture").addEventListener("click", () => sendExperiment("capture pair", "Capture pair"));
el("start-live").addEventListener("click", () => sendExperiment("start demo", "Start live demo"));
el("live-confirmed").addEventListener("change", renderWorkspace);
el("chat-form").addEventListener("submit", event => {
  event.preventDefault();
  const text = chatInput.value.trim();
  if (isSending() || !text) return;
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
    const label = button.dataset.label || (button.dataset.command === "status" ? "Check status" : "Start demo");
    sendExperiment(button.dataset.command, label);
  });
}

experimentMode.addEventListener("change", () => {
  if (conversation.mode !== experimentMode.value) newChat();
  if (experimentMode.value !== "live") {
    el("camera-panel").open = false;
  } else if (el("camera-resolution").value !== "calibrated") {
    el("camera-resolution").value = "calibrated";
    if (sides.some(live)) connect();
  }
  renderWorkspace();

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
  experimentMode.value = conversation.mode;
  renderWorkspace();
  if ((conversation.pumpDecisionPending || conversation.dry?.stage === "at_target") && conversation.mode === "printer" && !isSending()) {
    sendExperiment("cylinder run status", "Check cylinder run status");
  }
}).catch(() => {
  serviceUnavailable = true;
  renderWorkspace();
});
