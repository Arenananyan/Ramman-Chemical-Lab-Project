"""Text-only Codex conversation and the desk's limited action vocabulary."""
import re

from .printer_chat import MOVE_COMMAND
from .slide_assistant import COLORS, DROP_ACTIONS, slide_context


class ChatFailure(ValueError):
    """A conversational turn that can be retried without dispatching equipment."""


PROMPT = """Answer the operator naturally in the language of their message. Recent user, assistant
and lab entries are historical, including any device readings. Never report them as current.
You receive text only. Do not claim to have seen an image, moved equipment or read a device.
In printer mode, when the operator clearly requests a fresh reading, select the appropriate
listed read-only action. Use answer for ordinary questions, requests to explain a command,
and ambiguous instructions. Ask one short question if necessary. Only select measure point
when both pixels were selected in the current capture. For a new cylinder measurement select
detect object. The application collects observations locally. Never put device commands in
the action field except for the enumerated read-only actions. Never interpret a past approval
as permission for any action.

The operator can submit status, preview X Y Z [SPEED], move X Y Z [SPEED], move home, or
move to point NUMBER Z [SPEED]. Positions are in mm and speed is in mm/s. Moves require a
separate approve move. Home is X 100 Y 222 Z 200 at 30 mm/s. Registered capture Y is 222.94.
On the replacement bed, the Cylinder dry run · pump off control uses the A/B/C/D registration
and reports the black dome mark's height above the paper when both cameras match it. The operator
enters an absolute printer Z, previews and approves the lift, approach, descent and return home.
For that approach with a timed pulse, direct the operator to Cylinder run · pump pulse in Printer control.
After capture, the operator selects a supported pump, Z, and a pulse duration of 0.1 to 2 seconds.
The preview applies the saved outlet offset when calibrated and shows the selected settings. The head parks
with all pumps off. At the target the operator checks the selected outlet is over an open receiver or
secured in a catch cup and either approves the displayed pulse or selects Return without pulse.
The head lifts and returns home after OFF is acknowledged. The camera tracks the cylinder. The operator
verifies the dispensing outlet independently. Chat history cannot approve a pulse.
Position Raman probe uses its calibrated offset and positive working distance from the verified sample Z.
The head holds at the target with pumps off until Return home. The original-bed cylinder loop uses pump 1.
Timed PWM supports pumps 1 and 2. In Pump controls, choose a channel, direction, power percentage
and duration. For example, pump 2 run -40 1.5 previews pump 2 in reverse at 40% for 1.5 seconds.
The operator submits approve pump 2 run after reviewing. This sketch reports completion but has no output-state query.
On fixed-power controllers V3 supports two outputs and V4 supports four on D9 through D12.
Pump status reads the installed outputs. Pump off stops every output. Numbered fixed-power commands
include pump N on, pump N off and pump N pulse SECONDS (0.1–2). A numbered pulse requires
approve pump N pulse in the same chat. The unnumbered legacy pump on and pump pulse
SECONDS operate pump 1. The operator submits pump commands explicitly. Simulation and Live hardware have
a start demo command and a separate position check. Approve pulse explicitly confirms the pulse."""
CLIENT_ACTIONS = {"connect cameras", "capture pair", "detect object", "detect glass", "measure point"}
CLIENT_ACTIONS.update({"detect drops", *DROP_ACTIONS})
READ_ACTIONS = {"status", *CLIENT_ACTIONS}
DETECT = {
    "detect object", "detect the object", "find object", "find the object", "identify the object",
    "detect the cylinder", "հայտնաբերիր օբյեկտը", "գտիր օբյեկտը", "հայտնաբերել օբյեկտը",
}
POSITION = {
    "what's the printer position", "what's the printer's position", "what is the printer position",
    "what is the printer's position", "where is the printer head", "read the printer position",
    "check the printer position", "tell me the printer position", "printer position",
    "ցույց տուր տպիչի դիրքը", "ինչ դիրքում է տպիչը", "որն է տպիչի դիրքը", "ո՞րն է տպիչի դիրքը",
}
MEASURE = {"determine", "measure", "measure selected point", "determine coordinates", "get coordinates",
           "find the coordinates", "measure coordinates", "որոշիր", "որոշիր կոորդինատները"}
PREFIX = re.compile(r"^(?:(?:can|could|would) you (?:please )?|please |կարող ես )")
NUMBER = r"[+-]?(?:\d+(?:\.\d{1,3})?|\.\d{1,3})"
NAMED_MOVE = re.compile(
    rf"(move|preview)(?: the (?:printer|head))? to x\s*({NUMBER})[, ]+y\s*({NUMBER})[, ]+"
    rf"z\s*({NUMBER})(?: (?:at|speed) ({NUMBER})(?: mm/s)?)?"
)


def natural_route(text, selected):
    """Return (action, clarification). Never normalize an approval or a pump activation."""
    phrase = PREFIX.sub("", " ".join(text.casefold().replace("’", "'").replace("՞", "").split())
                        .rstrip("?!.։").strip()).strip()
    armenian = bool(re.search("[Ա-և]", text))
    if re.fullmatch(r"(detect|find|locate) (the |a )?(glass( slide)?|microscope slide)", phrase) or phrase == "գտիր ապակին":
        return "detect glass", None
    if phrase in DETECT:
        return "detect object", None
    if phrase in POSITION:
        return "status", None
    if phrase in {"connect cameras", "connect the cameras", "միացրու տեսախցիկները"}:
        return "connect cameras", None
    if phrase in {"capture pair", "capture a pair", "take a stereo pair", "նկարիր զույգը"}:
        return "capture pair", None
    if phrase in MEASURE:
        if selected:
            return "measure point", None
        if phrase in {"determine coordinates", "get coordinates", "find the coordinates", "measure coordinates"}:
            return "detect object", None
        return None, ("Ո՞ր կետը չափեմ։ Ընտրիր նույն նշագիծը երկու պատկերներում։" if armenian else
                      "Which point should I measure? Select the same mark in both images.")
    if MOVE_COMMAND.fullmatch(phrase):
        return phrase, None
    match = NAMED_MOVE.fullmatch(phrase)
    if match:
        canonical = " ".join(part for part in match.groups() if part is not None)
        if MOVE_COMMAND.fullmatch(canonical):
            return canonical, None
    if phrase in {"move home", "move the printer home", "move the head home", "go home"}:
        return "move home", None
    if phrase in {"turn on the pump", "activate the pump", "start the pump", "turn the pump on",
                   "միացրու պոմպը"}:
        return None, ("Բացիր «Պոմպերի կառավարում» բաժինը։ Ընտրիր պոմպը, ուղղությունը, հզորությունն ու տևողությունը, ապա նախադիտիր գործարկումը։"
                      if armenian else "Open Pump controls. Choose the pump, direction, power and duration, then preview the run.")
    if phrase in {"move", "move it", "move there", "move the printer", "move the head", "տեղափոխիր"}:
        return None, ("Ի՞նչ X, Y և Z դիրք ես ուզում՝ միլիմետրերով։" if armenian else
                      "What X, Y and Z in millimeters should I use for the move preview?")
    return None, None


def recent_turns(history):
    if not isinstance(history, list):
        return []
    return [{"role": turn["role"], "text": turn["text"][:1200]}
            for turn in history[-10:]
            if isinstance(turn, dict) and turn.get("role") in ("user", "assistant", "lab")
            and isinstance(turn.get("text"), str)]


def answer_question(model, text, request, *, allow_reads=False):
    slide = slide_context(request) if allow_reads else None
    supported = READ_ACTIONS if slide is not None else READ_ACTIONS - DROP_ACTIONS
    actions = ["answer", *sorted(supported)] if allow_reads else ["answer"]
    context = {"mode": request.get("mode"), "history": recent_turns(request.get("history")),
               "has_selection": request.get("has_selection") is True, "message": text}
    prompt = PROMPT
    fields = {"action": {"type": "string", "enum": actions}, "message": {"type": "string"}}
    if slide is not None:
        context["slide"] = slide
        prompt += """
For slide requests choose detect glass, detect drops, select drop, show raman coordinates or preview approach.
Preview approach only requests a local path preview. No movement is approved by this action.
Use show raman coordinates for any question about where the head would go. Use preview approach only
when the operator asks to position or preview. For a reply to a pending drop choice use choose drop.
Extract the expressly named color or drop number in drop_selector. An empty selector means use
the existing selection or ask the operator. Never guess a drop or invent coordinates, measurements,
focus, clearance or approval. The application resolves references and presents numbered choices.
Use answer for unrelated or ambiguous operations and for a request with additional unsupported
parameters or actions. Do not discard a requested Z, pump, dispensing or motion constraint."""
        fields["drop_selector"] = {"type": "string"}
    try:
        decision = model.decide(prompt, context, fields, message_limit=1800)
    except (OSError, ValueError) as error:
        raise ChatFailure(str(error)) from error
    if decision["action"] not in actions:
        raise ChatFailure("Codex returned an unsupported action. Please retry the question.")
    if decision["action"] in DROP_ACTIONS:
        selector = decision.get("drop_selector", "")
        if not isinstance(selector, str) or (selector not in COLORS | {""} and not re.fullmatch(r"[1-9][0-9]{0,2}", selector)):
            raise ChatFailure("Unknown drop selector. Choose a numbered drop or a color.")
        return decision["action"], selector
    return decision["action"], decision["message"]
