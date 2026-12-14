"""Serial transcripts for the exact timed_pwm_pump sketch, without opening a device."""
from collections import deque
import unittest
from unittest.mock import patch

from experiment.pump_chat import PumpChat, pump


class SerialTranscript:
    def __init__(self, replies=(), startup=b"", protocol=pump.PWM_FIRMWARE):
        self.replies = deque(replies)
        self.startup = startup
        self.in_waiting = len(startup)
        self.timeout = .5
        self.pump_protocol = protocol
        self.pwm_done = set()
        self.writes = []
        self.closed = False

    def write(self, data):
        self.writes.append(data)
        return len(data)

    def read(self, size):
        return self.startup[:size]

    def read_until(self, size):
        return self.replies.popleft() if self.replies else b""

    def close(self):
        self.closed = True


class PwmSerialTests(unittest.TestCase):
    def continuous(self, port):
        controller = PumpChat()
        with patch.dict("os.environ", {"PUMP_PORT": "memory"}), patch.object(pump, "open_pump", return_value=port), patch("experiment.pump_chat.Timer"):
            run = controller.start_continuous(2, -65, before_pulse=lambda: self.assertEqual(port.writes, []))
        return controller, run

    def test_continuous_requires_fresh_approval_and_reuses_signed_board_watchdog(self):
        port = SerialTranscript([b"2 Accepted\n", b"2 Accepted\n", b"Stopped\n", b"Stopped\n"])
        controller, run = self.continuous(port)
        self.assertFalse(controller.keepalive("different token"))
        self.assertTrue(controller.keepalive(run.continuous_token))
        with patch.dict("os.environ", {"PUMP_PORT": "memory"}):
            controller.respond(["pump", "1", "off"])
            self.assertIn("until stopped", controller.respond(["pump", "status"])[0])
            controller.respond(["pump", "off"])
        self.assertFalse(controller.keepalive(run.continuous_token))
        controller.expire_continuous(run)
        self.assertEqual(port.writes, [b"P2 -65 2.000\n", b"P2 -65 2.000\n", b"P1 0\n", b"0\n"])
        self.assertEqual(run.phase, "cancelled")
        self.assertTrue(port.closed)

    def test_late_keepalive_cannot_restart_an_expired_or_uncertain_run(self):
        for wake in ("late heartbeat", "expiry timer"):
            with self.subTest(wake=wake):
                port = SerialTranscript([b"2 Accepted\n", b"Stopped\n"])
                controller, run = self.continuous(port)
                run.lease_expires = 0
                if wake == "late heartbeat":
                    self.assertFalse(controller.keepalive(run.continuous_token))
                else:
                    controller.expire_continuous(run)
                self.assertFalse(controller.keepalive(run.continuous_token))
                self.assertEqual(run.phase, "failed")
                self.assertEqual(port.writes, [b"P2 -65 2.000\n", b"P2 0\n"])
                self.assertIsNone(controller.timed)

    def test_ambiguous_renewal_attempts_only_stops_then_blocks_further_renewals(self):
        port = SerialTranscript([b"2 Accepted\n", b""])
        controller, run = self.continuous(port)
        self.assertFalse(controller.keepalive(run.continuous_token))
        writes = list(port.writes)
        self.assertFalse(controller.keepalive(run.continuous_token))
        self.assertEqual(port.writes, writes)
        self.assertEqual(writes.count(b"P2 -65 2.000\n"), 2)
        self.assertIs(controller.timed, run)
        self.assertIn("stop unconfirmed", run.message)

    def test_queued_completion_prevents_renewal_from_starting_motor_again(self):
        port = SerialTranscript([b"2 Accepted\n", b"2 Done\n", b"Use P1 or P2\n", b"Stopped\n", b"Stopped\n"])
        controller, run = self.continuous(port)
        port.in_waiting = 7
        self.assertFalse(controller.keepalive(run.continuous_token))
        self.assertEqual(port.writes.count(b"P2 -65 2.000\n"), 1)
        self.assertEqual(run.phase, "failed")
        self.assertIsNone(controller.timed)

    def test_exact_boot_banner_or_two_non_actuating_replies_identify_pwm(self):
        port = SerialTranscript(startup=pump.PWM_BANNER + b"\r\n")
        self.assertEqual(pump.identify_board(port), pump.PWM_FIRMWARE)
        self.assertEqual(port.writes, [])
        port = SerialTranscript([b"", b"Invalid power\r\n", b"Use P1 or P2\r\n"])
        self.assertEqual(pump.identify_board(port), pump.PWM_FIRMWARE)
        self.assertEqual(port.writes, [b"?", b"\n", b"P!\n"])

    def test_legacy_identity_and_unknown_firmware(self):
        for version in (b"PUMP V1", b"PUMP V2", b"PUMP V3"):
            port = SerialTranscript([version + b"\r\n"])
            self.assertEqual(pump.identify_board(port), version.decode())
            self.assertEqual(port.writes, [b"?"])
            port.pump_protocol = version.decode()
            with self.assertRaisesRegex(pump.PumpError, "timed_pwm_pump"):
                pump.start_pwm(port, 1, -25, 220)
            self.assertEqual(port.writes, [b"?"])
        for last in (b"", b"Use P1 or P2"):
            port = SerialTranscript([b"", b"Invalid power\n", last])
            with self.assertRaises(pump.PumpError):
                pump.identify_board(port)
            self.assertEqual(port.writes, [b"?", b"\n", b"P!\n"])

    def test_signed_speed_fractional_time_and_interleaved_done(self):
        port = SerialTranscript([b"1 Accepted\r\n", b"1 Done\r\n", b"2 Accepted\r\n", b"2 Done\r\n"])
        pump.start_pwm(port, 1, 37, 123)
        pump.start_pwm(port, 2, -80, 2025)
        self.assertTrue(pump.finish_pwm(port, 2))
        self.assertTrue(pump.finish_pwm(port, 1))
        self.assertEqual(port.writes, [b"P1 37 0.123\n", b"P2 -80 2.025\n"])

    def test_missing_completion_gets_explicit_addressed_stop(self):
        port = SerialTranscript([b"", b"1 Done\n", b"Stopped\r\n"])
        self.assertFalse(pump.finish_pwm(port, 2))
        self.assertEqual(port.writes, [b"P2 0\n"])
        self.assertTrue(pump.finish_pwm(port, 1))

    def test_global_stop_handles_queued_completions_and_requires_ack(self):
        port = SerialTranscript([b"2 Done\n", b"1 Done\n", b"Stopped\n"])
        pump.stop(port)
        self.assertEqual(port.writes, [b"0\n"])
        self.assertFalse(port.pwm_done)
        with self.assertRaisesRegex(pump.PumpError, "Stopped"):
            pump.stop(port)

    def test_mismatched_ack_cannot_start_second_run_or_claim_success(self):
        port = SerialTranscript([b"2 Accepted\r\n", b"Invalid power\n", b"Use P1 or P2\n", b"Stopped\n"])
        with self.assertRaisesRegex(pump.PumpError, "1 Accepted"):
            pump.start_pwm(port, 1, -80, 500)
        self.assertEqual(port.writes, [b"P1 -80 0.500\n", b"!\nP!\nP1 0\n"])
        self.assertFalse(port.replies)
        self.assertFalse(port.closed)
        port = SerialTranscript([b""])
        with self.assertRaisesRegex(pump.PumpError, "Recovery stop unconfirmed"):
            pump.start_pwm(port, 1, 30, 500)
        self.assertTrue(port.closed)

    def test_late_ack_after_timeout_cannot_confirm_an_unanswered_new_stop(self):
        port = SerialTranscript([b"", b"Stopped\n", b"Invalid power\n", b"Use P1 or P2\n", b""])
        with self.assertRaisesRegex(pump.PumpError, "synchronized Stopped"):
            pump.stop_channel(port, 2)
        self.assertEqual(port.writes, [b"P2 0\n", b"!\nP!\nP2 0\n"])
        self.assertTrue(port.closed)

    def test_invalid_pwm_and_unsupported_manual_or_status_never_write(self):
        port = SerialTranscript()
        for args in ((3, 40, 0.5), (True, 20, 1), (1, 0, 1), (1, -101, 1),
                     (1, "5.5", 1), (2, 1, .0009), (1, 10, True), (1, 10, float("nan")),
                     (1, 10, float("inf")), (1, 10, 4294967.295), (1, 10, 4294967.296)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                pump.pwm_parameters(*args)
        self.assertEqual(pump.pwm_parameters("2", "-100", ".001"), (2, -100, 1))
        self.assertEqual(pump.pwm_parameters(1, 80, 5), (1, 80, 5000))
        with self.assertRaisesRegex(pump.PumpError, "timed run"):
            pump.start_manual(port)
        with self.assertRaisesRegex(pump.PumpError, "no output-state query"):
            pump.output_status(port)
        self.assertEqual(port.writes, [])

    def test_existing_pulse_path_uses_board_timer_and_runs_gate_before_command(self):
        port = SerialTranscript([b"2 Accepted\n", b"2 Done\n"])
        self.assertTrue(pump.pulse(port, .125, before_pulse=lambda: self.assertEqual(port.writes, []), channel=2))
        self.assertEqual(port.writes, [b"P2 100 0.125\n"])
        self.assertEqual(port.timeout, .5)

    def test_missing_done_blocks_legacy_pulse_completion_even_after_confirmed_off(self):
        port = SerialTranscript([b"1 Accepted\n", b"", b"Stopped\n"])
        with self.assertRaisesRegex(pump.PumpError, "completion message was missing"):
            pump.pulse(port, .125)
