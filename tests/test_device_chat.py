"""Device chat regression checks against an in-memory printer and serial port."""
import errno
import unittest
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from experiment.experimenter import MockPrinter
from experiment.printer_chat import printer_response
from experiment.pump_chat import PumpChat, pump


class PumpProtocolTests(unittest.TestCase):
    def setUp(self):
        self.control = PumpChat()
        self.port = MagicMock()
        self.port.__enter__.return_value = self.port
        self.port.write.side_effect = len
        patches = ExitStack()
        self.addCleanup(patches.close)
        self.open_port = patches.enter_context(patch.object(pump, "open_pump", return_value=self.port))
        patches.enter_context(patch.dict("os.environ", {"PUMP_PORT": "/dev/test-pump"}))
        patches.enter_context(patch.object(self.control, "schedule_expiry"))
        self.addCleanup(self.control.close)

    def writes(self):
        return [call.args[0] for call in self.port.write.call_args_list]

    def test_query_firmware_without_switching_output(self):
        for version in ("V1", "V2"):
            self.port.read_until.return_value = f"PUMP {version}\n".encode()
            message, token = self.control.respond(["pump", "firmware"])
            self.assertIn(version, message)
            self.assertIn("0.1–2.0", message)
            self.assertIsNone(token)
        self.assertEqual(self.writes(), [b"?", b"?"])

    def test_silent_sketch_reports_firmware_query_without_guessing_version(self):
        self.port.read_until.return_value = b""
        with self.assertRaisesRegex(ValueError, "No serial reply.*timed_pump.ino.*9600.*only 1 and 0"):
            self.control.respond(["pump", "firmware"])
        self.assertEqual(self.writes(), [b"?"])
        self.port.__exit__.assert_called_once()

    def test_bad_acknowledgements_abort_and_turn_off_after_an_uncertain_on(self):
        self.port.read_until.side_effect = [b"Pump OFF\n", b"PUMP V2\n", b"", b"Pump OFF\n"]
        with self.assertRaisesRegex(ValueError, "could not be confirmed"):
            self.control.respond(["pump", "on"])
        self.assertEqual(self.writes(), [b"S", b"?", b"O", b"S"])
        self.assertIsNone(self.control.token)
        self.port.close.assert_called_once()

    def test_failed_keepalive_attempts_off_and_stale_tokens_cannot_renew(self):
        self.port.read_until.side_effect = [
            b"Pump OFF\n", b"PUMP V2\n", b"Pump ON\n", b"ERR MANUAL\n", b"Pump OFF\n"
        ]
        _, token = self.control.respond(["pump", "on"])
        self.assertFalse(self.control.keepalive(token))
        self.assertFalse(self.control.keepalive(token))
        self.assertEqual(self.writes(), [b"S", b"?", b"O", b"K", b"S"])
        self.port.close.assert_called_once()

    def test_pulse_bounds_serial_errors_and_incomplete_pulse(self):
        for value in ("0.0999", "2.001", "NaN", "inf", "abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.control.respond(["pump", "pulse", value])
        self.open_port.assert_not_called()
        self.port.read_until.side_effect = [b"Pump OFF\n", b"PUMP V1\n", b"Pump ON\n", b""] * 2
        for seconds, command in (("0.1", b"P0100\n"), ("2", b"P2000\n")):
            with self.subTest(seconds=seconds), self.assertRaisesRegex(ValueError, "Pump DONE"):
                self.control.respond(["pump", "pulse", seconds])
            self.assertEqual(self.writes()[-4:], [b"S", b"?", command, b"S"])
        self.open_port.side_effect = OSError("port is busy")
        with self.assertRaisesRegex(ValueError, "port is busy"):
            self.control.respond(["pump", "off"])


class PumpSerialOpenTests(unittest.TestCase):
    def test_busy_port_reports_how_to_release_and_check_it(self):
        serial = MagicMock()
        with patch.dict("sys.modules", {"serial": serial}):
            for code in (errno.EBUSY, errno.EAGAIN):
                serial.Serial.side_effect = OSError(code, "Resource busy")
                with self.subTest(code=code), self.assertRaisesRegex(
                        pump.PumpError, "/dev/test-pump is busy.*Arduino Serial Monitor.*pump firmware"):
                    pump.open_pump("/dev/test-pump")


class PointTravelTests(unittest.TestCase):
    def test_home_uses_selected_travel_and_freezes_effective_axis_speeds(self):
        printer = MockPrinter()
        printer.state["toolhead"]["max_velocity"] = 42.5
        printer.state["motion_limits"]["max_z_velocity"] = 11
        request = {"text": "move home", "travel_speed_mm_s": 55, "thread_id": "desk"}
        with patch("experiment.printer_chat.SSHPrinter", return_value=printer), patch.dict(
                "os.environ", {"PRINTER_ALLOW_MOTION": "1"}):
            run, text = printer_response(request, None)
            self.assertIn("at 11 mm/s", text)
            self.assertIn("at 42.5 mm/s", text)
            self.assertEqual(run["plan"]["step_speeds_mm_s"], [11, 42.5])
            self.assertEqual(printer.submitted_scripts, [])
            printer.state["toolhead"]["max_velocity"] = 60
            printer.state["motion_limits"]["max_z_velocity"] = 30
            result, _ = printer_response({**request, "text": "approve move", "run_id": run["id"], "travel_speed_mm_s": 3}, run)
            self.assertEqual(result["phase"], "completed")
            self.assertEqual(printer.submitted_scripts, [
                "G90\nG1 Z200.000 F660.000000\nM400\nG1 X100.000 Y222.000 F2550.000000\nM400"])

    def test_explicit_typed_speed_overrides_selector_and_rejects_excessive_vertical_speed(self):
        printer = MockPrinter()
        request = {"text": "move 110 120 65 4.5", "travel_speed_mm_s": 50}
        with patch("experiment.printer_chat.SSHPrinter", return_value=printer), patch.dict(
                "os.environ", {"PRINTER_ALLOW_MOTION": "1"}):
            run, _ = printer_response(request, None)
            self.assertEqual(run["travel_speed_mm_s"], 4.5)
            self.assertEqual(run["plan"]["step_speeds_mm_s"], [4.5, 4.5])
            with self.assertRaisesRegex(ValueError, "Absolute speed"):
                printer_response({**request, "text": "move 110 120 65 50"}, None)
            for invalid in ("", None, True, 0.09, 61):
                with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "speed"):
                    printer_response({"text": "move 105 100 10", "travel_speed_mm_s": invalid}, None)
            self.assertEqual(printer.submitted_scripts, [])

    def test_firmware_limit_reduction_after_preview_blocks_approval(self):
        printer = MockPrinter()
        with patch("experiment.printer_chat.SSHPrinter", return_value=printer), patch.dict(
                "os.environ", {"PRINTER_ALLOW_MOTION": "1"}):
            run, _ = printer_response({"text": "move 110 120 45", "travel_speed_mm_s": 55}, None)
            printer.state["motion_limits"]["max_z_velocity"] = 25
            result, message = printer_response({"text": "approve move", "run_id": run["id"]}, run)
            self.assertEqual(result["phase"], "failed")
            self.assertIn("firmware velocity limit", message)
            self.assertFalse(printer.submitted_scripts)

    def test_point_below_start_traverses_high_then_descends_at_registered_xy(self):
        printer = MockPrinter()
        for obj, key in (("toolhead", "position"), ("motion_report", "live_position"),
                         ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            printer.state[obj][key][2] = 200
        with patch("experiment.printer_chat.SSHPrinter", return_value=printer), patch.dict(
                "os.environ", {"PRINTER_ALLOW_MOTION": "1"}):
            plan, text = printer_response({"text": "move 110 120 65 5"}, None)
            self.assertIn("Move in X/Y at Z 200.000 mm, then lower to Z 65.000 mm.", text)
            self.assertIn("X 110.000, Y 120.000, Z 200.000 mm → X 110.000, Y 120.000, Z 65.000 mm", text)
            printer_response({"text": "approve move", "run_id": plan["id"]}, plan)
            self.assertEqual(printer.submitted_scripts, [
                "G90\nG1 X110.000 Y120.000 F300.000000\nM400\nG1 Z65.000 F300.000000\nM400"
            ])

    def test_point_preview_requires_own_approval_and_settles_before_xy(self):
        printer = MockPrinter()
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch("experiment.printer_chat.SSHPrinter", return_value=printer))
        patches.enter_context(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1"}))
        request = {"text": "move 110 120 15 5", "thread_id": "marks"}
        plan, text = printer_response(request, None)
        self.assertEqual(plan["phase"], "awaiting")
        self.assertIn("X 100.000, Y 100.000, Z 15.000 mm → X 110.000, Y 120.000, Z 15.000 mm", text)
        approval = {"text": "approve move", "run_id": plan["id"], "thread_id": "unrelated"}
        with self.assertRaisesRegex(ValueError, "matching move preview"):
            printer_response(approval, plan)
        self.assertEqual(printer.submitted_scripts, [])
        approval["thread_id"] = "marks"
        self.assertEqual(printer_response(approval, plan)[0]["phase"], "completed")
        self.assertEqual(printer.submitted_scripts, [
            "G90\nG1 Z15.000 F300.000000\nM400\nG1 X110.000 Y120.000 F300.000000\nM400"
        ])
        with self.assertRaisesRegex(ValueError, "matching move preview"):
            printer_response(approval, plan)
