"""Operator commands for the connected printer."""
import os
import re
import time
from uuid import uuid4

from printer_client import PrinterError, SSHPrinter, checked, run_prepared
from printer_commands import error_info
from printer_policy import SafetyError, mesh_active, same_position

NUMBER = r"([+-]?(?:[0-9]+(?:\.[0-9]{1,3})?|\.[0-9]{1,3}))"
MOVE_COMMAND = re.compile(rf"(move|preview) {NUMBER} {NUMBER} {NUMBER}(?: {NUMBER})?")
DEFAULT_MOVE_SPEED = 5


def describe_position(values):
    return ", ".join(f"{axis} {value:.3f}" for axis, value in zip("XYZ", values)) + " mm"


def printer_response(request, run):
    command = " ".join(request["text"].lower().split())
    own_run = run if run and run["mode"] == "printer" and run["id"] == request.get("run_id") else None
    if command in {"approve move", "cancel"}:
        if own_run and own_run["phase"] == "expired":
            return own_run, "The move preview expired. Enter a new move command."
        if not own_run or own_run["phase"] != "awaiting":
            raise ValueError("There is no matching move preview to approve or cancel.")
        if command == "cancel":
            own_run["phase"] = "cancelled"
            return own_run, "Move cancelled."
        return own_run, execute_move(own_run)

    if command in {"status", "position", "վիճակ", "դիրք"}:
        state = printer_query({"action": "status"})["state"]
        report = state["motion_report"]
        mesh = state["bed_mesh"]
        mesh_status = (mesh["profile_name"] or "active") if mesh_active(mesh) else "off"
        return own_run, (
            f"{describe_position(report['live_position'])} · {state['webhooks']['state']} · "
            f"Homed axes {state['toolhead']['homed_axes'] or 'none'} · "
            f"Speed {report['live_velocity']:g} mm/s · Bed mesh {mesh_status}."
        )

    match = MOVE_COMMAND.fullmatch(command)
    if not match:
        return own_run, ("Use status, preview X Y Z [SPEED], or move X Y Z [SPEED]. "
                         "Coordinates are in printer mm. Speed is in mm/s and defaults to 5.")
    if run and run["phase"] == "awaiting":
        raise ValueError("Resolve the pending approval before preparing another move.")
    action, x, y, z, speed_text = match.groups()
    target = {"x": float(x), "y": float(y), "z": float(z)}
    speed = DEFAULT_MOVE_SPEED if speed_text is None else float(speed_text)
    plan = printer_query({"action": "absolute-preview", "target": target,
                          "speed_mm_s": speed})["plan"]
    if not plan["targets"]:
        return own_run, f"Already at {describe_position(plan['end'])}."
    path = (f"{describe_position(plan['start'])} → {describe_position(plan['end'])} "
            f"at {plan['speed_mm_s']:g} mm/s.")
    if action == "preview":
        return own_run, f"Straight-line preview. {path}"
    if os.environ.get("PRINTER_ALLOW_MOTION") != "1":
        return own_run, f"{path} Start the local server with PRINTER_ALLOW_MOTION=1 to enable approval."
    new_run = {"id": uuid4().hex, "mode": "printer", "phase": "awaiting",
               "expires": time.monotonic() + 120, "plan": plan, "motion": path}
    return new_run, f"{path} Check the entire path at the printer, then enter approve move or cancel."


def printer_query(request):
    try:
        return checked(SSHPrinter(), request)
    except (OSError, PrinterError, SafetyError) as error:
        raise ValueError(printer_error_message(error)) from error


def printer_error_message(error):
    message = error_info(error)["message"]
    if "run ./printerctl mesh-clear" in message:
        host = os.environ["SSH_HOST"]
        return ("Bed mesh is active. From the project folder, run "
                f"SSH_HOST={host} ./printer-control/printerctl mesh-clear in Terminal. "
                "Confirm with CLEAR, then preview the move again.")
    return message


def execute_move(run):
    run["phase"] = "failed"
    plan = run["plan"]
    try:
        if os.environ.get("PRINTER_ALLOW_MOTION") != "1":
            raise ValueError("Start the local server with PRINTER_ALLOW_MOTION=1 to enable motion.")
        result = run_prepared(SSHPrinter(), [], plan["speed_mm_s"], plan)
        if not same_position(result["reported_position"], plan["end"]):
            raise ValueError("The printer reported a different final position. Inspect the setup.")
    except (OSError, PrinterError, ValueError) as error:
        return f"Move could not be confirmed. {printer_error_message(error)}"
    run["phase"] = "completed"
    return f"Move complete. Printer reports {describe_position(result['reported_position'])}."
