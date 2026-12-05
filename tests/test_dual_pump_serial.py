"""Check dual-output serial addressing and manual lease isolation without hardware."""
from contextlib import ExitStack
import unittest
from unittest.mock import MagicMock, patch

from experiment.pump_chat import PumpChat, pump


class DualPumpSerialTests(unittest.TestCase):
    def setUp(self):
        self.port = MagicMock()
        self.port.write.side_effect = len
        self.port.__enter__.return_value = self.port
        self.chat = PumpChat()
        stack = self.enterContext(ExitStack())
        stack.enter_context(patch.object(pump, "open_pump", return_value=self.port))
        stack.enter_context(patch.dict("os.environ", {"PUMP_PORT": "/dev/test-pump"}))
        stack.enter_context(patch.object(self.chat, "schedule_expiry"))

    def replies(self, *lines):
        self.port.read_until.side_effect = (line.encode() + b"\n" for line in lines)

    def writes(self):
        return [call.args[0] for call in self.port.write.call_args_list]

    def test_v3_status_is_read_only(self):
        self.replies("PUMP V3", "D9 OFF D10 ON")
        message, token = self.chat.respond(["pump", "status"])
        self.assertIn("D9 OFF D10 ON", message)
        self.assertIsNone(token)
        self.assertEqual(self.writes(), [b"?", b"I"])

    def test_pump_two_is_unavailable_on_legacy_firmware(self):
        for command in ("on", "off", "pulse 0.1", "firmware"):
            for version in ("PUMP V1", "PUMP V2"):
                with self.subTest(command=command, version=version):
                    self.port.reset_mock()
                    self.replies(version)
                    with self.assertRaisesRegex(ValueError, "D10 requires PUMP V3"):
                        self.chat.respond(["pump", "2", *command.split()])
                    self.assertEqual(self.writes(), [b"?"])

    def test_checked_pump_two_pulse_and_callback(self):
        self.replies("PUMP V3", "D9 OFF D10 OFF", "Pump 2 ON", "Pump 2 DONE")
        gate = MagicMock(side_effect=lambda: self.assertEqual(self.writes(), [b"?", b"I"]))
        reply, token = self.chat.respond(["pump", "2", "pulse", "2"], before_pulse=gate)
        self.assertIn("pump 2 output OFF", reply)
        self.assertIsNone(token)
        gate.assert_called_once()
        self.assertEqual(self.writes(), [b"?", b"I", b"p2000\n"])

    def test_pump_two_refuses_when_pump_one_active(self):
        for command in ("on", "pulse 0.1"):
            self.port.reset_mock()
            self.replies("PUMP V3", "D9 ON D10 OFF")
            with self.assertRaisesRegex(ValueError, "current pump run"):
                self.chat.respond(["pump", "2", *command.split()])
            self.assertEqual(self.writes(), [b"?", b"I"])

    def test_wrong_channel_pulse_ack_aborts_without_retry(self):
        self.replies("PUMP V3", "D9 OFF D10 OFF", "Pump ON")
        with self.assertRaisesRegex(ValueError, "Pump 2 ON"):
            self.chat.respond(["pump", "2", "pulse", "0.1"])
        self.assertEqual(self.writes(), [b"?", b"I", b"p0100\n", b"s"])

    def test_numbered_off_does_not_end_sibling_lease(self):
        self.replies("PUMP V3", "D9 OFF D10 OFF", "Pump 2 ON",
                     "PUMP V3", "D9 OFF D10 ON", "Pump 2 ALIVE", "PUMP V3", "Pump 2 OFF")
        _, token = self.chat.respond(["pump", "2", "on"])
        self.chat.respond(["pump", "1", "off"])
        self.assertFalse(self.chat.keepalive("another lease"))
        self.assertTrue(self.chat.keepalive(token))
        self.assertIn("pump 2 output OFF", self.chat.respond(["pump", "2", "off"])[0])
        self.assertFalse(self.chat.keepalive(token))
        self.assertEqual(self.writes(), [b"?", b"I", b"o", b"?", b"I", b"k", b"?", b"s"])

    def test_pump_two_off_preserves_pump_one_manual_lease(self):
        self.replies("Pump OFF", "PUMP V3", "Pump ON", "PUMP V3", "Pump 2 OFF",
                     "Pump ALIVE", "Pump OFF")
        _, token = self.chat.respond(["pump", "1", "on"])
        self.chat.respond(["pump", "2", "off"])
        self.assertTrue(self.chat.keepalive(token))
        self.chat.respond(["pump", "off"])
        self.assertFalse(self.chat.keepalive(token))
        self.assertEqual(self.writes(), [b"S", b"?", b"O", b"?", b"s", b"K", b"S"])

    def test_numbered_off_failure_revokes_matching_lease(self):
        self.replies("PUMP V3", "D9 OFF D10 OFF", "Pump 2 ON",
                     "PUMP V3", "UNKNOWN", "Pump OFF")
        _, token = self.chat.respond(["pump", "2", "on"])
        with self.assertRaisesRegex(ValueError, "Pump 2 OFF"):
            self.chat.respond(["pump", "2", "off"])
        self.assertFalse(self.chat.keepalive(token))
        self.assertEqual(self.writes()[-3:], [b"?", b"s", b"S"])

    def test_global_off_accepts_in_flight_completion_from_either_output(self):
        for done in ("Pump DONE", "Pump 2 DONE"):
            self.port.reset_mock()
            self.replies(done, "Pump OFF")
            self.chat.respond(["pump", "off"])
            self.assertEqual(self.writes(), [b"S"])

    def test_expansion_pumps_require_v4_and_use_separate_pulse_bytes(self):
        for channel, pulse_byte in ((3, b"Q0100\n"), (4, b"q0100\n")):
            with self.subTest(channel=channel):
                self.port.reset_mock()
                self.replies("PUMP V3")
                with self.assertRaisesRegex(ValueError, "requires PUMP V4"):
                    self.chat.respond(["pump", str(channel), "pulse", "0.1"])
                self.assertEqual(self.writes(), [b"?"])

                self.port.reset_mock()
                self.replies("PUMP V4", "D9 OFF D10 OFF D11 OFF D12 OFF",
                             f"Pump {channel} ON", f"Pump {channel} DONE")
                message, _ = self.chat.respond(["pump", str(channel), "pulse", "0.1"])
                self.assertIn(f"pump {channel} output OFF", message)
                self.assertEqual(self.writes(), [b"?", b"I", pulse_byte])
