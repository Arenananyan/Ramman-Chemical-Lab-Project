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

    def test_model_actions_are_read_only_and_pump_start_remains_explicit(self):
        with patch.object(self.app.pump, "respond") as pump:
            self.assertIn("submit `pump on`", self.chat("Can you turn on the pump?")["messages"][0]["text"])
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
