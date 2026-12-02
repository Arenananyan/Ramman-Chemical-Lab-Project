"""Run state, operator approval and experiment dispatch."""
from datetime import datetime, timezone
import json
import os
import re
import subprocess
from threading import Lock
import time
from uuid import uuid4

from .experimenter import (
    ROOT, LiveExperimenter, PrinterError, SimulationExperimenter, coordinates, load_profile,
)
from .cylinder_loop import LOOP_START, PULSE_APPROVAL, advance_loop, prepare_approach
from .groq import CoordinatorError, GroqCoordinator
from .lab_assistant import CLIENT_ACTIONS, ChatFailure, answer_question, natural_route
from .printer_chat import STATUS_COMMANDS, is_printer_command, printer_response
from .pump_chat import PumpChat
from .scientist import GOAL, Scientist
from .stereo_chat import VISION_COMMANDS, StereoSession


START = {"start", "start demo", "run demo", "start experiment"}
APPROVE = {"yes", "yes position is correct", "yes its right", "yes the position is right",
           "approve", "approve pulse", "position is correct"}
REJECT = {"no", "no its wrong", "reject", "position is wrong", "cancel"}


class Experiment:
    def __init__(self, *, simulation_only=False, use_codex=False, runs_dir=ROOT / "runs" / "experiment"):
        self.lock = Lock()
        self.run = None
        self.deleted_threads = set()
        self.stereo = StereoSession()
        self.coordinator = None if use_codex else GroqCoordinator()
        self.scientist = Scientist(use_codex=use_codex)
        self.assistant = self.scientist.model if use_codex else None
        self.simulation_only = simulation_only
        self.runs_dir = runs_dir
        self.pump = PumpChat()

    def available(self):
        llm = {
            "groq_model": self.coordinator.model if self.coordinator and self.coordinator.configured else None,
            "scientist_engine": self.scientist.engine,
            "assistant_engine": self.assistant.model if self.assistant else None,
            "simulation_only": self.simulation_only,
            "printer_available": not self.simulation_only and bool(os.environ.get("SSH_HOST")),
        }
        if self.simulation_only:
            return {"live_available": False, "reason": "Server started in simulation-only mode.", **llm}
        try:
            load_profile()
        except (OSError, ValueError, KeyError) as error:
            return {"live_available": False, "reason": str(error), **llm}
        return {"live_available": True, **llm}

    def chat(self, request):
        text = request.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("Enter a message of up to 2000 characters.")
        thread = self.thread_id(request)
        text = text.strip()
        intent = " ".join(text.casefold().split())
        mode = request.get("mode")
        if mode not in (None, "printer", "simulation", "live"):
            raise ValueError("Unknown experiment mode.")
        discuss = request.get("chat_only") is True or intent.startswith("ask ")
        # Stopping manual operation is global, even when the originating chat was removed.
        if mode == "printer" and intent == "pump off" and not discuss:
            return self.pump_reply(intent)
        if thread in self.deleted_threads:
            raise ValueError("This chat was deleted.")
        pending = self.run
        if (pending and pending["phase"] == "awaiting" and pending["mode"] in {"live", "simulation"}
                and mode in {None, pending["mode"]} and pending.get("thread_id") == thread
                and (discuss or intent not in APPROVE | REJECT)):
            # A subsequent "yes" can now refer to this conversation instead of the pump.
            pending["needs_explicit_pulse"] = True
        internal = mode == "printer" and intent in VISION_COMMANDS and (
            intent not in CLIENT_ACTIONS or bool(request.get("capture_id")))
        if mode == "printer":
            pump_command = intent in {"pump on", "pump off", "pump firmware", "pump pulse"} or intent.startswith("pump pulse ")
            exact = (internal or intent.startswith("move to point ") or is_printer_command(intent) or pump_command
                     or intent in LOOP_START or intent == PULSE_APPROVAL)
        else:
            exact = intent in START | APPROVE | REJECT | {"status"}

        if mode == "printer" and not exact and not discuss:
            action, clarification = natural_route(text, request.get("has_selection") is True)
            if clarification:
                return self.reply(None, ("Lab assistant", clarification))
            if action:
                intent, exact = action, True
        if discuss or (not exact and self.assistant):
            if not self.assistant:
                raise ChatFailure("Conversational chat requires starting the desk with --scientist codex.")
            question = text.split(maxsplit=1)[1] if intent.startswith("ask ") else text
            action, answer = answer_question(self.assistant, question, request,
                                             allow_reads=mode == "printer" and not discuss)
            if action == "answer":
                return self.reply(None, ("Lab assistant", answer))
            intent = action

        if not internal and intent in CLIENT_ACTIONS and mode == "printer":
            if self.simulation_only:
                raise ValueError("Server started in simulation-only mode.")
            if intent == "measure point" and request.get("has_selection") is not True:
                return self.reply(None, ("Lab assistant", "Select the same mark in both captured images."))
            return {"client_action": intent}
        request = {**request, "text": intent}
        if not self.lock.acquire(blocking=False):
            raise ValueError("An equipment command is in progress.")
        try:
            if thread in self.deleted_threads:
                raise ValueError("This chat was deleted.")
            if mode == "printer" and intent.startswith("pump "):
                pending = self.run
                if (pending and pending.get("loop_stage") and pending["phase"] == "awaiting"
                        and time.monotonic() <= pending["expires"] and intent != "pump firmware"):
                    raise ValueError("Use the cylinder loop pulse approval or cancel the loop before operating the pump.")
                return self.pump_reply(intent)
            return self.respond(intent, request)
        finally:
            self.lock.release()

    def pump_reply(self, intent):
        if self.simulation_only:
            raise ValueError("Server started in simulation-only mode.")
        message, token = self.pump.respond(intent.split())
        response = self.reply(None, ("Pump", message))
        if token:
            response["pump_token"] = token
        return response

    @staticmethod
    def thread_id(request):
        thread = request.get("thread_id")
        if thread is not None and (not isinstance(thread, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", thread)):
            raise ValueError("Invalid chat identifier.")
        return thread

    def delete_thread(self, request):
        thread = self.thread_id(request)
        if thread is None:
            raise ValueError("Choose the chat to delete.")
        with self.lock:
            self.deleted_threads.add(thread)
            if self.run and self.run["phase"] == "awaiting":
                owner = self.run.get("thread_id")
                legacy_owner = owner is None and request.get("run_id") == self.run["id"]
                if owner == thread or legacy_owner:
                    self.run["phase"] = "cancelled"
            self.stereo.forget_thread(thread)
        return {"deleted": True}

    def respond(self, intent, request):
        run = self.run
        thread = self.thread_id(request)
        if run and run["phase"] == "awaiting" and time.monotonic() > run["expires"]:
            run["phase"] = "expired"
        if run and run.get("thread_id") != thread:
            if run["phase"] == "awaiting" and (intent in START | LOOP_START or intent.startswith(("move ", "preview "))):
                raise ValueError("Another chat has a pending approval. Resolve it in that chat first.")
            run = None
        if request.get("mode") == "printer":
            if self.simulation_only:
                raise ValueError("Server started in simulation-only mode.")
            if intent in VISION_COMMANDS:
                return self.stereo.respond(intent, request)
            if intent in LOOP_START:
                if run and run["phase"] == "awaiting":
                    raise ValueError("Resolve the pending approval before starting a cylinder loop.")
                self.run, messages = prepare_approach(self.stereo, request, run)
                return self.reply(self.run, *messages)
            if run and run.get("loop_stage") and intent in {"approve move", PULSE_APPROVAL, "cancel"}:
                self.run, messages = advance_loop(self.stereo, self.pump, request, run)
                return self.reply(self.run, *messages)
            if intent == PULSE_APPROVAL:
                raise ValueError("There is no matching cylinder loop pulse to approve.")
            point_move = intent.startswith("move to point ")
            if point_move:
                request = {**request, "text": self.stereo.move_command(request)}
            if (intent == "approve move" and run and run.get("capture_id") and
                    run["id"] == request.get("run_id") and run["phase"] == "awaiting"):
                try:
                    if any(request.get(key) != run[key] for key in ("capture_id", "setup_id")):
                        raise ValueError("Camera setup changed.")
                    pair = self.stereo.require_current(request)
                    if (self.stereo.verified_setup != pair["setup"] or
                            pair.get("reference_version") != run.get("reference_version")):
                        raise ValueError("Physical reference changed.")
                except ValueError:
                    run["phase"] = "cancelled"
                    return self.reply(run, ("Printer", "Capture or camera setup changed. Measure again and preview a new move."))
            if point_move:
                visible_run, message = printer_response(request, run, point_move=True)
            else:
                visible_run, message = printer_response(request, run)
            if visible_run is not None:
                visible_run["thread_id"] = thread
                if point_move and visible_run is not run:
                    visible_run.update(capture_id=request["capture_id"], setup_id=request["setup_id"],
                                       reference_version=self.stereo.require_current(request).get("reference_version"))
                self.run = visible_run
            result = self.reply(visible_run, ("Printer", message))
            if intent in STATUS_COMMANDS:
                result["observed_at"] = datetime.now(timezone.utc).isoformat()
            return result
        if intent in START:
            if run and run["phase"] == "awaiting":
                raise ValueError("Resolve the current position check before starting another run.")
            result = self.start(request)
            self.run["thread_id"] = thread
            return result
        if intent in APPROVE | REJECT:
            if run and (run["mode"] == "printer" or request.get("mode", run["mode"]) != run["mode"]):
                raise ValueError("The run belongs to a different mode.")
            if run and run["phase"] == "expired" and request.get("run_id") == run["id"]:
                return self.reply(run, ("Coordinator", "The position check expired. Start a new run."))
            if not run or run["phase"] != "awaiting" or request.get("run_id") != run["id"]:
                raise ValueError("There is no matching position check to approve. Start a new run.")
            if run.get("needs_explicit_pulse") and intent in {"yes", "approve"}:
                return self.reply(run, ("Coordinator", "Is this approval for the pump? Use Approve pulse or submit `approve pulse` after checking the head position."))
            run["phase"] = "cancelled"
            if intent in REJECT:
                if run["mode"] == "simulation":
                    return self.simulation_reply(
                        run, ("Operator", "Rejected the head position."),
                        ("Manager", "Run cancelled. The pump stayed off."),
                    )
                return self.reply(run, ("Coordinator", "Run cancelled. The pump was not activated."))
            return self.dispense(run)
        if run and request.get("mode", run["mode"]) != run["mode"]:
            run = None
        if intent == "status":
            return self.reply(run, ("Coordinator", f"Run status: {run['phase']}." if run else "Ready for a demo."))
        if self.coordinator and self.coordinator.configured:
            context = {"phase": run["phase"] if run else "idle",
                       "mode": run["mode"] if run else request.get("mode"),
                       "observation": run.get("observation") if run else None}
            try:
                action, answer = self.coordinator.chat(request["text"], context)
            except CoordinatorError as error:
                return self.reply(run, ("Coordinator", str(error)))
            if action == "suggest_start":
                answer += " Click Start demo to begin."
            if run and run["phase"] == "awaiting":
                answer += " Use the position buttons or answer yes or no to decide."
            return self.reply(run, ("Groq coordinator", answer))
        return self.reply(run, ("Coordinator", "Say “start demo” or “status”. Once the head arrives, say “yes” or “no” to confirm its position."))

    def start(self, request):
        mode = request.get("mode")
        if mode not in {"simulation", "live"}:
            raise ValueError("Choose simulation or live mode.")
        if mode == "simulation":
            experimenter = SimulationExperimenter(request.get("layout", "short-left"))
            return self.start_simulation(experimenter)
        if self.simulation_only:
            raise ValueError("Server started in simulation-only mode.")

        run = {"id": uuid4().hex, "phase": "positioning", "mode": mode}
        self.run = run
        messages = []
        try:
            if request.get("verified_setup") is not True:
                raise ValueError("Check the live setup before starting.")
            profile = load_profile()
            experimenter = LiveExperimenter(profile)
            field, target = experimenter.observe(request.get("frames"), self.runs_dir / run["id"])
            messages.append(("Vision", f"Fitted cylinder top at {coordinates(field)} in the camera field."))
            observation = {
                "mode": mode, "cylinder_top_in_field_mm": field,
                "registered_target_in_printer_mm": target, "clearance_z_mm": profile["clearance_z_mm"],
            }
            run["observation"] = observation
            if self.coordinator and self.coordinator.configured:
                action, summary = self.coordinator.handoff(observation)
                messages.append(("Groq coordinator", summary))
                if action == "hold":
                    raise ValueError("The Groq coordinator held the vision-to-motion handoff.")
            target = experimenter.move(target)
        except (OSError, PrinterError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            run["phase"] = "failed"
            return self.reply(run, *messages, ("Coordinator", f"Run stopped before pumping. {error}"))
        run.update(phase="awaiting", experimenter=experimenter, target=target,
                   expires=time.monotonic() + 120)
        return self.reply(run, *messages, ("Motion", f"Head reported at {coordinates(target)}."),
                          ("Coordinator", "Is the head in the right position over the object? Check both views, then answer yes or no."))

    def start_simulation(self, experimenter):
        run = {"id": uuid4().hex, "phase": "positioning", "mode": "simulation",
               "experimenter": experimenter}
        self.run = run
        messages = [
            ("Operator", GOAL),
            ("Manager", "Measure both vessels before selecting a target."),
        ]
        try:
            vessels = experimenter.observe()
            run["vessels"] = [
                {"id": vessel.vessel_id, "height_mm": vessel.height_mm,
                 "x_mm": vessel.x_mm, "y_mm": vessel.y_mm}
                for vessel in vessels
            ]
            readings = "; ".join(
                f"{vessel.vessel_id}: {vessel.height_mm:g} mm high at "
                f"X {vessel.x_mm:g}, Y {vessel.y_mm:g} mm" for vessel in vessels
            )
            messages.append(("Experimenter", f"Simulated camera measured {readings}."))
            vessel_id, reason = self.scientist.choose_vessel(vessels)
            scientist = f"Scientist ({self.scientist.engine})"
            decision = f"Selected vessel {vessel_id}." if vessel_id else "Requested a stop."
            messages.append((scientist, f"{decision} {reason}"))
            if not vessel_id:
                raise ValueError("The scientist did not select a target.")
            vessel = next((reading for reading in vessels if reading.vessel_id == vessel_id), None)
            if vessel is None or any(
                vessel.height_mm >= other.height_mm for other in vessels if other is not vessel
            ):
                raise ValueError("The target must be the uniquely shorter vessel in this measurement.")
            messages.append(("Manager", f"Position the simulated head above vessel {vessel_id}."))
            target = experimenter.move(vessel)
            run["selected_vessel"] = vessel_id
            messages.append(("Experimenter", f"Mock printer confirmed {coordinates(target)}."))
        except (OSError, PrinterError, ValueError) as error:
            run["phase"] = "failed"
            return self.simulation_reply(run, *messages, ("Manager", f"Run stopped. {error}"))
        run.update(phase="awaiting", target=target, expires=time.monotonic() + 120)
        messages.append(("Manager", f"Approve the head position above vessel {vessel_id} to run the simulated pump."))
        return self.simulation_reply(run, *messages)

    def dispense(self, run):
        run["phase"] = "failed"
        simulation = run["mode"] == "simulation"
        try:
            result = run["experimenter"].pulse(run["target"])
        except (OSError, PrinterError, ValueError, subprocess.TimeoutExpired) as error:
            if simulation:
                return self.simulation_reply(
                    run, ("Operator", "Approved the head position."),
                    ("Manager", f"Simulated pulse failed. {error}"),
                )
            return self.reply(run, ("Pump", f"Pulse could not be confirmed. Inspect the setup before trying again. {error}"))
        run["phase"] = "completed"
        if simulation:
            return self.simulation_reply(
                run, ("Operator", "Approved the head position."),
                ("Manager", "Run one simulated pump pulse."),
                ("Experimenter", result), ("Manager", "Simulation complete."),
            )
        return self.reply(run, ("Pump", result), ("Coordinator", "Run complete."))

    def simulation_reply(self, run, *messages):
        folder = self.runs_dir / run["id"]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / "events.jsonl").open("a", encoding="utf-8") as log:
                for role, message in messages:
                    event = {"time": datetime.now(timezone.utc).isoformat(), "role": role, "message": message}
                    log.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            messages += (("Manager", "Could not save the simulation log."),)
        return self.reply(run, *messages)

    @staticmethod
    def reply(run, *messages):
        result = {"run_id": run["id"] if run else None, "phase": run["phase"] if run else "idle",
                  "messages": [{"role": role, "text": text} for role, text in messages]}
        if run:
            result["mode"] = run["mode"]
        if run and run.get("vessels"):
            result["simulation"] = {
                "vessels": run["vessels"],
                "selected_vessel": run.get("selected_vessel"),
                "target_mm": run.get("target"),
            }
        if run and run.get("loop_stage"):
            result["loop_stage"] = run["loop_stage"]
        if run and "motion" in run:
            result["motion"] = run["motion"]
        return result
