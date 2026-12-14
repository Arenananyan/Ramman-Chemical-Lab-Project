"""Reviewed replacement-bed motion, with an optional separately approved timed pulse."""
import json
import os
import time
from uuid import uuid4

from .experimenter import ROOT, vector
from .printer_chat import ActiveBedMesh, describe_position, execute_move, printer_error_message, printer_query
from .pump_chat import pump as pump_driver
from .stereo_chat import field_id
from printer_policy import (
    SafetyError, check_state, check_target, firmware_speed_limits, fixed_z_offset,
    mesh_active, number, plan_absolute, same_position, travel_limits,
)

HOME = (100., 222., 200.)
CAMERA_POSE = tuple(json.loads((ROOT / "vision/replacement-bed-20261203.json").read_text())["capture_printer_xyz_mm"])
TRAVEL_Z = 205.
# Prior stock-nozzle contact on this cylinder. Local cap clearance is confirmed by the operator.
CONTACT_Z = 84.
FRESH_SECONDS = 120
PULSE_APPROVAL_SECONDS = 120


def read_stationary():
    state = printer_query({"action": "status"})["state"]
    try:
        if mesh_active(state.get("bed_mesh")):
            raise ActiveBedMesh("Bed mesh compensation is active.")
        start, _ = check_state(state, stationary=True, required_axes="xyz", z_offset=fixed_z_offset(state))
        timestamp = number(state["toolhead"].get("print_time"), "Printer motion timestamp")
    except SafetyError as error:
        raise ValueError(printer_error_message(error)) from error
    return state, {"capture_pose": start, "motion_time": timestamp}


def require_same_pose(actual, expected):
    if (actual["motion_time"] != expected["motion_time"]
            or not same_position(actual["capture_pose"], expected["capture_pose"])):
        raise ValueError("The printer has moved. Start a fresh dry run.")


def checked_z(value):
    z = number(value, "Confirmed printer Z")
    if z != round(z, 3) or not CONTACT_Z < z < TRAVEL_Z:
        raise ValueError(f"Enter an absolute printer Z above {CONTACT_Z:g} and below {TRAVEL_Z:g} mm "
                         "with up to three decimal places. Verify clearance over the cap at this location.")
    return z


def preview(stage, request, state, pose, legs):
    if os.getenv("PRINTER_ALLOW_MOTION") != "1":
        raise ValueError("Motion is disabled on this server.")
    limits = travel_limits(state)
    xy_limit, z_limit = firmware_speed_limits(state)
    previous = pose["capture_pose"]
    motion = [describe_position(previous)]
    for endpoint, speed in legs:
        check_target(endpoint, limits)
        if speed > (xy_limit if previous[2] == endpoint[2] else z_limit):
            raise ValueError("A dry-run leg exceeds the current firmware velocity limit.")
        motion.append(f"{describe_position(endpoint)} at {speed:g} mm/s")
        previous = endpoint
    return {"mode": "printer", "phase": "awaiting", "dry_stage": stage, "id": uuid4().hex,
            "thread_id": field_id(request, "thread_id"), "expires": time.monotonic() + FRESH_SECONDS,
            "pose": pose, "legs": legs, "motion": " → ".join(motion),
            "limits": limits, "z_offset": fixed_z_offset(state)}


def prepare_capture(request):
    state, pose = read_stationary()
    x, y, z = pose["capture_pose"]
    if same_position((x, y, z), CAMERA_POSE):
        return None, [("Camera", "Ready to capture at the registered camera position.")]
    transit = max(round(z, 3), TRAVEL_Z)
    legs = [((round(x, 3), round(y, 3), transit), 5),
            ((*CAMERA_POSE[:2], transit), 5), (CAMERA_POSE, 5)]
    run = preview("prepare", request, state, pose, legs)
    return run, [("Printer", "Review the pump-off path to the camera position. " + run["motion"])]


def current_cap(stereo, request):
    pair = stereo.require_current(request)
    if not pair["finished"] or pair["reason"] or pair.get("dry_cap_xy") is None:
        raise ValueError("Detect the cylinder in a fresh replacement-bed stereo pair.")
    if time.monotonic() >= pair["started"] + FRESH_SECONDS:
        raise ValueError("The stereo pair expired. Capture the cylinder again.")
    xy = vector(pair["dry_cap_xy"], 2)
    if not all(0 <= value <= 200 for value in xy):
        raise ValueError("The measured center is outside the registered bed.")
    if not same_position(pair["before"]["capture_pose"], CAMERA_POSE):
        raise ValueError("Capture the cylinder at the registered camera position.")
    return pair, [round(value, 3) for value in xy]


def checked_duration(value):
    seconds = number(value, "Pulse duration")
    return pump_driver.pulse_duration_ms(seconds) / 1000


def cylinder_channel(data):
    # Clients predating the selector could only request D9.
    channel = data.get("cylinder_pump_channel", 1)
    if type(channel) is not int or channel not in (1, 2):
        raise ValueError("Select pump 1 or pump 2 for the cylinder run.")
    return channel


def cylinder_power(data):
    power = data.get("cylinder_power_percent", 100)
    if type(power) is not int or power == 0 or abs(power) > 100:
        raise ValueError("Choose forward or reverse and a whole-number power from 1 to 100%.")
    return power


def pump_label(run):
    power = cylinder_power(run)
    direction = "forward" if power > 0 else "reverse"
    return f"Pump {cylinder_channel(run)} ({direction}, {abs(power)}%)"


def check_pump_support(pump, run):
    channel = str(cylinder_channel(run))
    if cylinder_power(run) != 100:
        pump.respond(["pump", channel, "pwm", "firmware"])
    elif channel == "2":
        pump.respond(["pump", channel, "firmware"])


def confirm_channel(request, run):
    if cylinder_channel(request) != cylinder_channel(run):
        raise ValueError("Confirm the same pump that was selected in the cylinder preview.")
    if cylinder_power(request) != cylinder_power(run):
        raise ValueError("The pump power or direction differs from the reviewed approach.")


def prepare_route(stereo, request, *, with_pump=False):
    pair, xy = current_cap(stereo, request)
    z = checked_z(request.get("target_z"))
    seconds = checked_duration(request.get("pulse_seconds")) if with_pump else None
    state, pose = read_stationary()
    require_same_pose(pose, pair["before"])
    high = (*xy, TRAVEL_Z)
    low = (*xy, z)
    legs = [((*CAMERA_POSE[:2], TRAVEL_Z), 5), (high, 10)]
    # As in the supervised run, approach the last 15 mm at reduced speed.
    if z + 15 < TRAVEL_Z:
        legs.append(((*xy, z + 15), 5))
    legs.extend([(low, 2), (high, 5), ((*HOME[:2], TRAVEL_Z), 10), (HOME, 5)])
    run = preview("review", request, state, pose, legs)
    run.update(target_z=z, capture_id=pair["capture_id"], setup_id=pair["setup_id"],
               reference_version=pair["reference_version"], cap_xy=xy,
               expires=pair["started"] + FRESH_SECONDS)
    if with_pump:
        channel = cylinder_channel(request)
        run.update(pump_enabled=True, pulse_seconds=seconds, cylinder_pump_channel=channel,
                   cylinder_power_percent=cylinder_power(request))
        return run, [("Printer", f"Review the approach to absolute printer Z {z:g} mm for {pump_label(run)}. "
                                 f"The pump stays off pending approval of one {seconds:g}-second pulse at the target. "
                                 "Check the approach and return path. " + run["motion"])]
    return run, [("Printer", f"Dry run to absolute printer Z {z:g} mm with the pump off. Check nozzle and tubing "
                             "clearance above the cap and along the full path before approving. " + run["motion"])]


def confirm_off(pump):
    # PumpChat returns only after its serial driver receives the board's OFF acknowledgement.
    message, _ = pump.respond(["pump", "off"])
    return "Pump", message


def read_run_stationary(run):
    if os.getenv("PRINTER_ALLOW_MOTION") != "1":
        raise ValueError("Motion is disabled on this server.")
    state, current = read_stationary()
    if travel_limits(state) != run["limits"] or fixed_z_offset(state) != run["z_offset"]:
        raise ValueError("Printer settings changed since preview. Inspect the setup.")
    return state, current


def checked_stationary(run):
    state, current = read_run_stationary(run)
    require_same_pose(current, run["pose"])
    return state


def follow_route(run, legs, state, messages, *, dwell_at=None):
    for target, speed in legs:
        plan = plan_absolute(state, dict(zip("xyz", target)), speed, clearance_path=True)
        if plan["firmware_limits_mm"] != run["limits"] or plan["z_offset_mm"] != run["z_offset"]:
            raise ValueError("Printer settings changed since preview. Inspect the setup.")
        if plan["targets"]:
            leg = {"plan": plan}
            result = execute_move(leg)
            if leg["phase"] != "completed":
                raise ValueError(result)
            messages.append(("Printer", result))
            if dwell_at == target:
                time.sleep(3)
        state, current = read_stationary()
        if not same_position(current["capture_pose"], target):
            raise ValueError("The printer did not confirm the expected waypoint. Inspect the setup.")
    return current


def matching_capture(pair, run):
    return (all(pair[key] == run[key] for key in ("capture_id", "setup_id", "reference_version"))
            and pair.get("dry_cap_xy") is not None
            and [round(n, 3) for n in pair["dry_cap_xy"]] == run["cap_xy"])


def approve_route(stereo, pump, request, run):
    stage = run.get("dry_stage") if run else None
    commands = {"prepare": "approve dry preparation", "review": "approve dry run"}
    if (stage not in commands or request["text"] != commands[stage] or run["phase"] != "awaiting"
            or run["id"] != request.get("run_id") or run["thread_id"] != request.get("thread_id")):
        raise ValueError("There is no matching dry-run approval.")
    if time.monotonic() >= run["expires"]:
        run["phase"] = "expired"
        raise ValueError("The dry-run preview expired. Start a fresh dry run.")
    if request.get("clearance_confirmed") is not True:
        raise ValueError("Confirm nozzle and tubing clearance for the displayed path before moving.")
    if stage == "review" and checked_z(request.get("target_z")) != run["target_z"]:
        raise ValueError("The confirmed Z differs from the preview. Preview the new Z first.")
    with_pump = stage == "review" and run.get("pump_enabled") is True
    if with_pump:
        confirm_channel(request, run)
        if "pulse_seconds" in request and number(request["pulse_seconds"], "Pulse duration") != run["pulse_seconds"]:
            raise ValueError("The pulse duration differs from the preview.")

    # Consume this token before device I/O; uncertain motion must never be replayed.
    run["phase"] = "failed"
    messages = []
    try:
        if os.getenv("PRINTER_ALLOW_MOTION") != "1":
            raise ValueError("Motion is disabled on this server.")
        if stage == "review":
            pair, _ = current_cap(stereo, request)
            if not matching_capture(pair, run):
                raise ValueError("The camera setup or detected cylinder changed. Capture again.")
        messages.append(confirm_off(pump))
        if with_pump:
            check_pump_support(pump, run)
        state = checked_stationary(run)
        if time.monotonic() >= run["expires"]:
            raise ValueError("The preview expired before motion began. Start a fresh run.")
        dwell_at = (*run["cap_xy"], run["target_z"]) if stage == "review" and not with_pump else None
        # The final three legs are the vertical lift, level traverse, and descent at home.
        legs = run["legs"][:-3] if with_pump else run["legs"]
        current = follow_route(run, legs, state, messages, dwell_at=dwell_at)
        if with_pump:
            pending = {**run, "pose": current, "id": uuid4().hex, "dry_stage": "at_target", "phase": "awaiting",
                       "expires": time.monotonic() + PULSE_APPROVAL_SECONDS}
            try:
                messages.append(confirm_off(pump))
                checked_stationary(pending)
            except (OSError, ValueError) as error:
                pending["pulse_unavailable"] = True
                messages.append(("Printer", f"Reached the target, but the final check failed. {error} "
                                 "Inspect the setup and use Return without pulse to recheck OFF and position."))
                return pending, messages
            messages.append(("Printer", f"Stationary at the confirmed Z with the pump off. Verify the outlet for "
                             f"{pump_label(run)} is aligned with the open receiver before "
                             "approving one pulse, or return without pumping."))
            return pending, messages
        messages.append(confirm_off(pump))
        run["phase"] = "completed"
        message = ("Ready to capture at the registered camera position." if stage == "prepare" else
                   f"Dry run complete. Reached absolute Z {run['target_z']:g} mm and returned to {describe_position(HOME)}.")
        messages.append(("Printer", message))
    except (OSError, ValueError) as error:
        messages.append(("Printer", f"Dry run stopped. {error}"))
    return run, messages


def finish_pump_run(stereo, pump, request, run, *, dispense):
    command = "approve cylinder pulse" if dispense else "return without pulse"
    if (not run or run.get("dry_stage") != "at_target" or run.get("pump_enabled") is not True
            or run["phase"] != "awaiting" or run["id"] != request.get("run_id")
            or run["thread_id"] != request.get("thread_id") or request.get("text") != command):
        raise ValueError("There is no matching at-target approval.")
    if dispense:
        confirm_channel(request, run)
        if run.get("pulse_unavailable") or time.monotonic() >= run["expires"]:
            raise ValueError("Pulse approval is unavailable. Use Return without pulse.")
        if request.get("receiver_confirmed") is not True:
            raise ValueError("Confirm the open receiver, aligned outlet and pulse duration at the target.")
        if not {"target_z", "pulse_seconds"}.issubset(request):
            raise ValueError("Confirm the reviewed pulse duration and absolute Z for this run.")
    if (("target_z" in request and checked_z(request["target_z"]) != run["target_z"])
            or ("pulse_seconds" in request and number(request["pulse_seconds"], "Pulse duration") != run["pulse_seconds"])):
        raise ValueError("The pulse or Z differs from the reviewed approach.")

    def check_before_pulse():
        keys = {key: request.get(key, run[key]) for key in ("capture_id", "setup_id", "thread_id")}
        pair = stereo.require_current(keys)
        if not pair["finished"] or pair["reason"] or not matching_capture(pair, run):
            raise ValueError("The camera setup or detected cylinder changed.")
        checked_stationary(run)
        if run.get("pulse_unavailable") or time.monotonic() >= run["expires"]:
            raise ValueError("Pulse approval expired or was withdrawn before the pump could start.")

    # Experiment's equipment lock serializes callers. Consume the token before the serial port opens.
    run["phase"] = "failed"
    messages = []
    try:
        if dispense:
            channel = cylinder_channel(run)
            power = cylinder_power(run)
            action = ["pulse"] if power == 100 else ["run", str(power)]
            pulse, _ = pump.respond(["pump", str(channel), *action, str(run["pulse_seconds"])],
                                    before_pulse=check_before_pulse)
            messages.append(("Pump", pulse))
        messages.append(confirm_off(pump))
        state, current = read_run_stationary(run)
        if not dispense and same_position(current["capture_pose"], HOME):
            run["phase"] = "completed"
            messages.append(("Printer", f"Already stationary at {describe_position(HOME)} with "
                             f"{pump_label(run)} off."))
            return run, messages
        require_same_pose(current, run["pose"])
    except (OSError, ValueError) as error:
        if dispense:
            try:
                messages.append(confirm_off(pump))
            except (OSError, ValueError) as off_error:
                messages.append(("Pump", f"Pump OFF could not be confirmed. {off_error}"))
        # No return leg was dispatched. A new token can only authorize a verified pump-off return.
        pending = {**run, "phase": "awaiting", "id": uuid4().hex, "pulse_unavailable": True}
        messages.append(("Printer", f"Run stopped before return travel. {error} "
                         "Inspect the setup. Return without pulse will recheck pump OFF and printer position."))
        return pending, messages

    try:
        follow_route(run, run["legs"][-3:], state, messages)
        messages.append(confirm_off(pump))
        run["phase"] = "completed"
        messages.append(("Printer", f"Returned to {describe_position(HOME)} with "
                         f"{pump_label(run)} off."))
    except (OSError, ValueError) as error:
        messages.append(("Printer", f"Return stopped. Inspect the printer before further motion. {error}"))
    return run, messages
