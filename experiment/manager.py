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
from .groq import CoordinatorError, GroqCoordinator
from .printer_chat import printer_response
from .pump_chat import PumpChat
from .scientist import GOAL, Scientist


START = {"start", "start demo", "run demo", "start experiment"}
APPROVE = {"yes", "yes position is correct", "yes its right", "yes the position is right",
           "approve", "position is correct"}
REJECT = {"no", "no its wrong", "reject", "position is wrong", "cancel"}


class Experiment:
    def __init__(self, *, simulation_only=False, use_codex=False, runs_dir=ROOT / "runs" / "experiment"):
        self.lock = Lock()
        self.run = None
        self.coordinator = None if use_codex else GroqCoordinator()
        self.scientist = Scientist(use_codex=use_codex)
        self.simulation_only = simulation_only
        self.runs_dir = runs_dir
        self.pump = PumpChat()

    def available(self):
        llm = {
            "groq_model": self.coordinator.model if self.coordinator and self.coordinator.configured else None,
            "scientist_engine": self.scientist.engine,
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
        if not isinstance(text, str) or not text.strip() or len(text) > 120:
            raise ValueError("Enter a message of up to 120 characters.")
        words = text.lower().split()
        if request.get("mode") == "printer" and words[0] == "pump":
            if self.simulation_only:
                raise ValueError("Server started in simulation-only mode.")
            message, token = self.pump.respond(words)
            response = self.reply(None, ("Pump", message))
            if token:
                response["pump_token"] = token
            return response
        intent = re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()
        if not self.lock.acquire(blocking=False):
            raise ValueError("An equipment command is in progress.")
        try:
            return self.respond(intent, request)
        finally:
            self.lock.release()

    def respond(self, intent, request):
        run = self.run
        if run and run["phase"] == "awaiting" and time.monotonic() > run["expires"]:
            run["phase"] = "expired"
        if request.get("mode") == "printer":
            if self.simulation_only:
                raise ValueError("Server started in simulation-only mode.")
            visible_run, message = printer_response(request, run)
            if visible_run is not None:
                self.run = visible_run
            return self.reply(visible_run, ("Printer", message))
        if intent in START:
            if run and run["phase"] == "awaiting":
                raise ValueError("Resolve the current position check before starting another run.")
            return self.start(request)
        if intent in APPROVE | REJECT:
            if run and (run["mode"] == "printer" or request.get("mode", run["mode"]) != run["mode"]):
                raise ValueError("The run belongs to a different mode.")
            if run and run["phase"] == "expired" and request.get("run_id") == run["id"]:
                return self.reply(run, ("Coordinator", "The position check expired. Start a new run."))
            if not run or run["phase"] != "awaiting" or request.get("run_id") != run["id"]:
                raise ValueError("There is no matching position check to approve. Start a new run.")
            run["phase"] = "cancelled"
            if intent in REJECT:
                if run["mode"] == "simulation":
                    return self.simulation_reply(
                        run, ("Operator", "Rejected the head position."),
                        ("Manager", "Run cancelled. The pump stayed off."),
                    )
                return self.reply(run, ("Coordinator", "Run cancelled. The pump was not activated."))
            return self.dispense(run)
        if run and run["mode"] == "printer":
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
        if run and "motion" in run:
            result["motion"] = run["motion"]
        return result
