"""Exercise timed PWM approvals through the desk with an in-memory Nano."""
import os
from threading import Event, Thread
import unittest
from unittest.mock import MagicMock, patch

from experiment.manager import Experiment
from experiment.pump_chat import pump


class TimedPWMDeskTests(unittest.TestCase):
    def setUp(self):
        self.app = Experiment()
        self.port = MagicMock()
        self.port.timeout = .01
        self.port.pump_protocol = pump.PWM_FIRMWARE
        self.port.pwm_done = set()
        self.port.__enter__.return_value = self.port
        self.port.write.side_effect = len
        self.port.read_until.return_value = b"2 Accepted\n"
        self.open = self.enterContext(patch.object(pump, "open_pump", return_value=self.port))
        self.enterContext(patch.dict(os.environ, {"PUMP_PORT": "memory"}))
        self.timer = self.enterContext(patch("experiment.pump_chat.Timer"))
        self.addCleanup(self.shutdown)

    def shutdown(self):
        self.port.read_until.side_effect = None
        self.port.read_until.return_value = b"Stopped\n"
        self.app.pump.close()

    def chat(self, text, thread="desk", **fields):
        return self.app.chat({"mode": "printer", "thread_id": thread, "text": text, **fields})

    def writes(self):
        return [entry.args[0] for entry in self.port.write.call_args_list]

    def approve(self, seconds="5.25"):
        preview = self.chat("pump 2 run -45 " + seconds)
        return self.chat("approve pump 2 run", run_id=preview["run_id"])

    def test_preview_approval_and_completion(self):
        preview = self.chat("pump 2 run -45 5.25")
        self.assertEqual((preview["phase"], preview["power_percent"], preview["pulse_seconds"]), ("awaiting", -45, 5.25))
        self.assertEqual(self.writes(), [])
        rid = preview["run_id"]
        for text, thread, token in [("approve pump 1 run", "desk", rid), ("approve pump 2 pulse", "desk", rid),
                                    ("yes", "desk", rid), ("approve pump 2 run", "other", rid),
                                    ("approve pump 2 run", "desk", "stale")]:
            with self.subTest(text=text, thread=thread, token=token), self.assertRaises(ValueError):
                self.chat(text, thread, run_id=token)
        active = self.chat("approve pump 2 run", run_id=rid, power_percent=100, pulse_seconds=1)
        self.assertEqual(active["phase"], "pulsing")
        self.assertEqual(self.writes(), [b"P2 -45 5.250\n"])
        with self.assertRaises(ValueError):
            self.chat("move home", thread="another")
        with self.assertRaises(ValueError):
            self.chat("approve pump 2 run", run_id=rid)
        with self.assertRaises(ValueError):
            self.app.delete_thread({"thread_id": "desk"})
        self.assertEqual(self.chat("pump run status", run_id=rid)["phase"], "pulsing")
        self.port.read_until.return_value = b"2 Done\n"
        self.app.pump.finish_timed(self.app.pump.timed)
        self.assertEqual(self.chat("pump run status", run_id=rid)["phase"], "completed")
        self.assertIsNone(self.app.pump.timed)

    def test_global_stop_and_selected_channel_stop(self):
        active = self.approve("1200")
        job = self.app.pump.timed
        self.port.read_until.return_value = b"Stopped\n"
        with self.app.lock:
            self.chat("pump 1 off", "other")
            self.assertIs(self.app.pump.timed, job)
            self.chat("pump off", "other")
        self.app.pump.finish_timed(job)
        self.assertEqual(self.writes(), [b"P2 -45 1200.000\n", b"P1 0\n", b"0\n"])
        self.assertEqual(self.chat("pump run status", run_id=active["run_id"])["phase"], "cancelled")

    def test_missing_done_distinguished_from_unconfirmed_stop(self):
        for stop_reply, stop_uncertain in [(b"Stopped\n", False), (b"", True)]:
            with self.subTest(stop_uncertain=stop_uncertain):
                self.port.read_until.side_effect = None
                self.port.read_until.return_value = b"2 Accepted\n"
                active = self.approve()
                self.port.read_until.side_effect = lambda size: stop_reply if self.writes()[-1] == b"P2 0\n" else b""
                self.app.pump.finish_timed(self.app.pump.timed)
                result = self.chat("pump run status", run_id=active["run_id"])
                self.assertEqual(result["phase"], "failed")
                self.assertEqual(self.app.pump.timed is not None, stop_uncertain)
                if stop_uncertain:
                    with self.assertRaisesRegex(ValueError, "timed pump run"):
                        self.chat("move home")
                    self.port.read_until.side_effect = None
                    self.port.read_until.return_value = b"Stopped\n"
                    self.chat("pump off", "other")
                    self.assertIsNone(self.app.pump.timed)

    def test_bad_inputs_and_legacy_firmware_never_start_pwm(self):
        for command in ("pump 3 run -20 1", "pump 2 run 0 1", "pump 2 run -5.1 4", "pump 2 run 100 -1",
                        "pump 1 run 1 nan", "pump 2 run 101 1", "pump 2 run 25"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.chat(command)
        self.assertEqual(self.writes(), [])
        self.port.pump_protocol = "PUMP V3"
        with self.assertRaisesRegex(ValueError, "timed_pwm_pump"):
            self.chat("pump 1 run 25 3")
        self.port.pump_protocol = pump.PWM_FIRMWARE
        preview = self.chat("pump 1 run 25 3")
        self.port.pump_protocol = "PUMP V3"
        with self.assertRaisesRegex(ValueError, "timed_pwm_pump"):
            self.chat("approve pump 1 run", run_id=preview["run_id"])
        self.assertEqual(self.writes(), [])

    def test_stop_during_board_identification_withdraws_preview(self):
        respond = self.app.pump.respond
        def intercept(words, **kwargs):
            if words == ["pump", "2", "pwm", "firmware"]:
                self.port.read_until.return_value = b"Stopped\n"
                self.chat("pump off", thread="other")
            return respond(words, **kwargs)
        with patch.object(self.app.pump, "respond", side_effect=intercept):
            preview = self.chat("pump 2 run -45 3")
        self.assertEqual(preview["phase"], "cancelled")
        with self.assertRaises(ValueError):
            self.chat("approve pump 2 run", run_id=preview["run_id"])
        self.assertEqual(self.writes(), [b"0\n"])

    def test_unsupported_manual_start_cannot_change_pwm_outputs(self):
        for number in ("1", "2"):
            with self.assertRaisesRegex(ValueError, "timed run"):
                self.chat(f"pump {number} on")
        self.assertEqual(self.writes(), [])

    def test_blocking_cylinder_run_can_be_interrupted(self):
        accepted, done = Event(), Event()
        errors = []
        def ack(size):
            if self.writes()[-1] == b"0\n":
                return b"Stopped\n"
            accepted.set()
            return b"1 Accepted\n"
        self.port.read_until.side_effect = ack
        def dispense():
            try:
                self.app.pump.respond(["pump", "1", "run", "25", "2"], before_pulse=lambda: None)
            except ValueError as error:
                errors.append(str(error))
            finally:
                done.set()
        thread = Thread(target=dispense, daemon=True)
        thread.start()
        self.assertTrue(accepted.wait(1))
        self.chat("pump off", "another")
        self.assertTrue(done.wait(1))
        self.assertIn("stopped", errors[0])
        self.assertEqual(self.writes(), [b"P1 25 2.000\n", b"0\n"])
