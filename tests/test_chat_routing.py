from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiment.codex import cli_error
from experiment.experimenter import MockPrinter
from experiment.lab_assistant import ChatFailure
from experiment.manager import Experiment


class ConversationRoutingTest(unittest.TestCase):
    def setUp(self):
        self.app = Experiment(use_codex=True)
        self.printer = MockPrinter()
        self.addCleanup(self.app.pump.close)
        patcher = patch("experiment.printer_chat.SSHPrinter", return_value=self.printer)
        patcher.start()
        self.addCleanup(patcher.stop)
        environment = patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1"})
        environment.start()
        self.addCleanup(environment.stop)

    def chat(self, text, thread="first", **params):
        return self.app.chat({"text": text, "mode": "printer", "thread_id": thread, **params})

    def test_fresh_reads_and_armenian_selection(self):
        with patch.object(self.app.assistant, "decide", side_effect=AssertionError("unexpected model call")):
            self.assertEqual(self.chat("Can you detect the object?")["client_action"], "detect object")
            reading = self.chat("What’s the printer position?")
            self.assertIn("X 100.000", reading["messages"][0]["text"])
            self.assertIn("+00:00", reading["observed_at"])
            self.printer.state["motion_report"]["live_position"][0] = 104
            self.assertIn("X 104.000", self.chat("ցույց տուր տպիչի դիրքը")["messages"][0]["text"])
            self.assertEqual(self.chat("որոշիր", has_selection=True)["client_action"], "measure point")
            self.assertIn("same mark", self.chat("determine")["messages"][0]["text"])

    def test_slide_language_actions_receive_context_and_cannot_dispatch_motion(self):
        context = {"has_capture": True, "analyzed": True, "has_glass": True, "selected": 1,
                   "pending": "preview approach", "drops": [
                       {"id": 1, "color": "blue", "status": "matched", "raman_xy_mm": [99, 99]},
                       {"id": 2, "color": {}, "status": "review"}]}
        for action, selector in [("show raman coordinates", "blue"), ("preview approach", "1")]:
            with patch.object(self.app.assistant, "decide", return_value={
                    "action": action, "message": "Understood.", "drop_selector": selector}) as model:
                result = self.chat("What about that one in the new picture?", slide_context=context)
            self.assertEqual(result, {"client_action": action, "drop_selector": selector})
            received = model.call_args.args[1]["slide"]
            self.assertEqual(received["selected"], 1)
            self.assertEqual(received["pending"], "preview approach")
            self.assertEqual(received["drops"], [{"id": 1, "color": "blue", "status": "matched"}])
        for action, selector in [("approve move", ""), ("preview approach", "X99 Y99")]:
            with patch.object(self.app.assistant, "decide", return_value={
                    "action": action, "message": "OK", "drop_selector": selector}), self.assertRaises(ChatFailure):
                self.chat("Take it from here", slide_context=context)
        self.assertFalse(self.printer.submitted_scripts)
        self.assertIsNone(self.app.run)

    def test_connection_readout_only_checks_printer_status_and_usb_presence(self):
        with TemporaryDirectory() as tmp:
            port = Path(tmp, "serial")
            with patch.dict("os.environ", {"SSH_HOST":"test", "PUMP_PORT":str(port)}), patch.object(self.app.pump, "respond") as pump:
                self.assertFalse(self.app.connections()["pump_usb_present"])
                port.touch()
                info = self.app.connections()
                self.assertTrue(info["pump_usb_present"])
                self.assertEqual(info["printer"], "connected")
                pump.assert_not_called()
        self.assertFalse(self.printer.submitted_scripts)

    def test_pump_placement_request_points_to_its_own_shift_controls(self):
        with patch.object(self.app.assistant, "decide", side_effect=AssertionError("unexpected model call")), \
                patch.object(self.app.pump, "respond") as pump:
            result = self.chat("Please move pump 2 over the glass")
        self.assertIn("select pump 2", result["messages"][0]["text"])
        self.assertIn("Preview pump approach", result["messages"][0]["text"])
        self.assertIsNone(result["run_id"])
        self.assertFalse(self.printer.submitted_scripts)
        pump.assert_not_called()

    def test_model_actions_are_read_only_and_pump_start_remains_explicit(self):
        with patch.object(self.app.pump, "respond") as pump:
            self.assertIn("Open Pump controls", self.chat("Can you turn on the pump?")["messages"][0]["text"])
            with patch.object(self.app.assistant, "decide", return_value={"action": "status", "message": "Reading"}):
                self.assertIn("Homed axes", self.chat("Give me the latest location")["messages"][0]["text"])
                with self.assertRaises(ChatFailure):
                    self.chat("Retry the previous answer", chat_only=True)
            pump.assert_not_called()
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_status_flag_reads_current_printer_state(self):
        with patch.object(self.app.assistant, "decide", side_effect=AssertionError("unexpected model call")):
            self.assertIn("X 100.000", self.chat("status")["messages"][0]["text"])
            self.printer.state["motion_report"]["live_position"][0] = 110
            reading = self.chat("--status")
        self.assertIn("X 110.000", reading["messages"][0]["text"])
        self.assertIn("+00:00", reading["observed_at"])
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_pending_move_survives_chat_ambiguity_failure_retry_and_other_thread(self):
        preview = self.chat("Please move the head to X 101, Y 100, Z 5 at 5 mm/s")
        self.assertEqual(preview["phase"], "awaiting")
        run_id = preview["run_id"]
        with patch.object(self.app.assistant, "decide", return_value={"action": "answer", "message": "A millimeter."}):
            self.assertEqual(self.chat("How long is a mm?", run_id=run_id)["messages"][0]["text"], "A millimeter.")
            self.chat("move it", run_id=run_id)
            self.chat("approve move", run_id=run_id, chat_only=True)
            self.chat("yes?", thread="second", run_id=run_id)
        with patch.object(self.app.assistant, "decide", side_effect=ValueError("offline")):
            with self.assertRaises(ChatFailure):
                self.chat("Explain the previous reply", run_id=run_id)
        with patch.object(self.app.assistant, "decide", return_value={"action":"approve move","message":"OK"}):
            with self.assertRaises(ChatFailure):
                self.chat("What happens next?", run_id=run_id)
        with self.assertRaisesRegex(ValueError, "no matching"):
            self.chat("approve move", thread="second", run_id=run_id)
        self.assertEqual(self.app.run["phase"], "awaiting")
        self.assertEqual(self.printer.submitted_scripts, [])
        self.assertEqual(self.chat("cancel", run_id=run_id)["phase"], "cancelled")

    def test_delete_and_late_requests_do_not_orphan_approvals(self):
        run_id = self.chat("move home")["run_id"]
        self.app.delete_thread({"thread_id":"other", "run_id":run_id})
        self.assertEqual(self.app.run["phase"], "awaiting")
        self.app.delete_thread({"thread_id":"first"})
        self.app.delete_thread({"thread_id":"first"})
        self.assertEqual(self.app.run["phase"], "cancelled")
        with self.assertRaisesRegex(ValueError, "deleted"):
            self.chat("approve move", run_id=run_id)
        with self.assertRaisesRegex(ValueError, "deleted"):
            self.chat("move home")
        self.assertEqual(self.chat("move home", thread="second")["phase"], "awaiting")
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_mesh_recovery_requires_its_own_confirmation_then_previews_a_lift_before_xy(self):
        mesh = self.printer.state["bed_mesh"]
        mesh["profile_name"] = "default"
        prompt = self.chat("move home")
        self.assertTrue(prompt["mesh_clear_required"])
        token = prompt["run_id"]
        with patch.object(self.app.assistant, "decide", return_value={"action": "answer", "message": "Review the preview."}):
            self.chat("yes", run_id=token)
        self.assertEqual(self.app.run["phase"], "awaiting")
        for text, thread, run_id in [
            ("approve move", "first", token),
            ("clear mesh and retry preview", "second", token), ("clear mesh and retry preview", "first", "old")
        ]:
            with self.subTest(text=text, thread=thread, run_id=run_id), self.assertRaises(ValueError):
                self.chat(text, thread, run_id=run_id)
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        self.assertEqual(self.printer.submitted_scripts, [])
        preview = self.chat("clear mesh and retry preview", run_id=token)
        self.assertNotEqual(preview["run_id"], token)
        self.assertNotIn("mesh_clear_required", preview)
        self.assertEqual(preview["phase"], "awaiting")
        self.assertEqual(self.app.run["plan"]["targets"], [[100, 100, 200], [100, 222, 200]])
        self.assertIn("Raise to Z 200.000 mm, then move in X/Y.", preview["motion"])
        self.assertEqual(self.printer.submitted_scripts, [])
        for text in ("clear mesh and retry preview", "approve move"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.chat(text, run_id=token)
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"])["phase"], "completed")
        self.assertEqual(len(self.printer.submitted_scripts), 1)

    @patch.dict("os.environ", {"RAMAN_AUTO_CLEAR_MESH": "1"})
    def test_automatic_mesh_clear_retries_preview_and_waits_for_move_approval(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        with patch.object(self.printer, "request", wraps=self.printer.request) as requests:
            preview = self.chat("move home")
        actions = [call.args[0]["action"] for call in requests.call_args_list]
        self.assertEqual(actions, ["absolute-preview", "mesh-clear", "absolute-preview"])
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "")
        self.assertNotIn("mesh_clear_required", preview)
        self.assertEqual(preview["phase"], "awaiting")
        self.assertEqual(self.app.run["plan"]["targets"], [[100, 100, 200], [100, 222, 200]])
        self.assertEqual(self.printer.submitted_scripts, [])
        approved = self.chat("approve move", run_id=preview["run_id"])
        self.assertEqual(approved["phase"], "completed")
        self.assertEqual(len(self.printer.submitted_scripts), 1)

    @patch.dict("os.environ", {"RAMAN_AUTO_CLEAR_MESH": "1"})
    def test_automatic_mesh_clear_stops_if_fresh_preview_finds_another_active_mesh(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        printer_request = self.printer.request

        def reload_after_clear(request):
            reply = printer_request(request)
            if request["action"] == "mesh-clear":
                self.printer.state["bed_mesh"]["profile_name"] = "reloaded"
            return reply

        with patch.object(self.printer, "request", side_effect=reload_after_clear) as requests:
            result = self.chat("move home")
        self.assertEqual([call.args[0]["action"] for call in requests.call_args_list],
                         ["absolute-preview", "mesh-clear", "absolute-preview"])
        self.assertEqual(result["phase"], "failed")
        self.assertNotIn("mesh_clear_required", result)
        with self.assertRaises(ValueError):
            self.chat("approve move", run_id=result["run_id"])
        self.assertEqual(self.printer.submitted_scripts, [])

    @patch.dict("os.environ", {"RAMAN_AUTO_CLEAR_MESH": "1", "PRINTER_ALLOW_MOTION": "0"})
    def test_automatic_mesh_clear_requires_printer_control(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        with patch.object(self.printer, "request", wraps=self.printer.request) as requests:
            with self.assertRaisesRegex(ValueError, "printer control"):
                self.chat("move home")
        self.assertEqual([call.args[0]["action"] for call in requests.call_args_list], ["absolute-preview"])
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_mesh_prompt_cancel_expiry_failure_and_read_only_preview(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        for resolution in ("cancel", "expire", "busy", "retry"):
            token = self.chat("preview 110 120 20")["run_id"]
            confirm = "clear mesh and retry preview"
            if resolution == "cancel":
                self.assertEqual(self.chat("cancel", run_id=token)["phase"], "cancelled")
            elif resolution == "expire":
                self.app.run["expires"] = 0
            elif resolution == "busy":
                self.printer.state["print_stats"]["state"] = "printing"
                self.assertEqual(self.chat(confirm, run_id=token)["phase"], "failed")
                self.printer.state["print_stats"]["state"] = "standby"
            else:
                preview = self.chat(confirm, run_id=token)
                self.assertEqual(preview["phase"], "completed")
                self.assertIn("Preview.", preview["messages"][-1]["text"])
                self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "")
                break
            with self.assertRaisesRegex(ValueError, "matching bed mesh"):
                self.chat(confirm, run_id=token)
            self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_global_stop_remains_available_on_an_old_tab_while_equipment_is_busy(self):
        self.app.delete_thread({"thread_id": "first"})
        with self.app.lock, patch.object(self.app.pump, "respond", return_value=("OFF", None)) as pump:
            self.assertEqual(self.chat("pump off")["messages"][0]["text"], "OFF")
            with self.assertRaisesRegex(ValueError, "deleted"):
                self.chat("pump off", chat_only=True)
            pump.assert_called_once_with(["pump", "off"])

    def test_yes_after_a_conversational_followup_requires_explicit_pulse_approval(self):
        app = Experiment(simulation_only=True, use_codex=True)
        with TemporaryDirectory() as directory:
            app.runs_dir = Path(directory)
            with patch.object(app.scientist, "choose_vessel", return_value=("A", "shorter")):
                started = app.chat({"mode": "simulation", "text": "start demo", "thread_id": "demo"})
            context = {"mode": "simulation", "thread_id": "demo", "run_id": started["run_id"]}
            with patch.object(app.assistant, "decide", return_value={"action": "answer", "message": "Would you like the height?"}):
                app.chat({**context, "text": "What did you observe?"})
            self.assertEqual(app.chat({**context, "text": "yes"})["phase"], "awaiting")
            self.assertEqual(app.run["experimenter"].pulses, [])
            self.assertEqual(app.chat({**context, "text": "approve pulse"})["phase"], "completed")
            self.assertEqual(app.run["experimenter"].pulses, [0.5])

    def test_cli_diagnostics_do_not_echo_the_conversation(self):
        self.assertIn("launch environment", cli_error(1, "Operation not permitted: PRIVATE PROMPT"))
        self.assertIn("network access", cli_error(1, "stream disconnected"))
        self.assertNotIn("PRIVATE", cli_error(1, "PRIVATE PROMPT"))
