from time import monotonic
import unittest
from unittest.mock import patch

from experiment.manager import Experiment


class NumberedPumpWebTests(unittest.TestCase):
    def setUp(self):
        self.app = Experiment()
        self.commands = []
        self.activations = []

        def dispatch(words, *, before_pulse=None):
            self.commands.append(words)
            if before_pulse:
                before_pulse()
            if "on" in words or "pulse" in words:
                self.activations.append(words)
            return "Board acknowledgement.", "manual-lease" if "on" in words else None

        patcher = patch.object(self.app.pump, "respond", side_effect=dispatch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def chat(self, text, thread="first", **fields):
        return self.app.chat({"mode": "printer", "thread_id": thread, "text": text, **fields})

    def test_approval_binds_channel_chat_duration_and_single_use(self):
        preview = self.chat("pump 2 pulse 1.5")
        self.assertEqual(preview["pump_channel"], 2)
        self.assertEqual(preview["pulse_seconds"], 1.5)
        self.assertEqual(self.activations, [])
        request = {"run_id": preview["run_id"]}
        for text, thread in [("approve pump 1 pulse", "first"), ("approve move", "first"),
                             ("approve pump 2 pulse", "other")]:
            with self.subTest(text=text, thread=thread), self.assertRaises(ValueError):
                self.chat(text, thread, **request)
        self.chat("approve pump 2 pulse", pulse_seconds=2, pump_channel=1, **request)
        self.assertEqual(self.activations, [["pump", "2", "pulse", "1.5"]])
        with self.assertRaises(ValueError):
            self.chat("approve pump 2 pulse", **request)
        self.assertEqual(len(self.activations), 1)

    def test_off_expiry_cancel_and_deletion_revoke_approval(self):
        for stop in ("pump off", "pump 2 off", "cancel", "expiry", "delete"):
            with self.subTest(stop=stop):
                preview = self.chat("pump 2 pulse 0.5", thread=stop.replace(" ", "-"))
                thread = stop.replace(" ", "-")
                if stop == "expiry":
                    self.app.run["expires"] = 0
                elif stop == "delete":
                    self.app.delete_thread({"thread_id": thread})
                else:
                    self.chat(stop, thread, run_id=preview["run_id"])
                with self.assertRaises(ValueError):
                    self.chat("approve pump 2 pulse", thread, run_id=preview["run_id"])
        self.assertEqual(self.activations, [])

    def test_cylinder_reservation_blocks_second_pump_and_standalone_approval(self):
        self.app.run = {"id": "cylinder", "mode": "printer", "phase": "awaiting", "thread_id": "first",
                        "dry_stage": "at_target", "pump_enabled": True, "expires": monotonic() + 30}
        for text in ("pump 2 on", "pump 2 pulse 0.5", "approve pump 2 pulse"):
            with self.assertRaises(ValueError):
                self.chat(text, run_id="cylinder")
        self.chat("pump status")
        self.chat("pump off", thread="other")
        self.assertEqual(self.commands, [["pump", "status"], ["pump", "off"]])
        self.assertTrue(self.app.run["pulse_unavailable"])

    def test_manual_channel_identity_and_simulation_isolation(self):
        for channel in (1, 2):
            answer = self.chat(f"pump {channel} on")
            self.assertEqual(answer["manual_channel"], channel)
            self.assertEqual(answer["pump_token"], "manual-lease")
            self.chat(f"pump {channel} off")
        self.app.simulation_only = True
        for text in ("pump status", "pump 2 on", "pump 2 off", "pump 2 pulse 1.0"):
            with self.assertRaisesRegex(ValueError, "simulation-only"):
                self.chat(text)
        self.assertEqual(self.activations, [["pump", "1", "on"], ["pump", "2", "on"]])
