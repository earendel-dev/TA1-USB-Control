"""Check GL repeats, SP pauses, and worker control without a physical adapter."""

import subprocess
import sys
import time
import unittest
from unittest.mock import call, patch
from ta1usb import Client
from ta1usb.generator import configuration, hex_word
from ta1usb.model import ROOT, DeviceError
from ta1usb.service import Controller


class Clock:
    def __init__(self): self.value = 100.0
    def __call__(self): return self.value
    def advance(self, seconds): self.value += seconds


class GeneratorTests(unittest.TestCase):
    def test_stock_hex_and_32_data_words(self):
        self.assertEqual(configuration({}, "windows")["buffer"], [0x0AA0] + [0x8000]*32)
        config = configuration({"first-word": "1234", "fill": "AAAA"}, "windows")
        self.assertEqual(config["buffer"], [0x1234] + [0xAAAA]*32)
        self.assertEqual(config["sp_us"], 10000)
        self.assertEqual(config["control"], 0)
        self.assertEqual(hex_word(1234), 1234)
        for invalid in ({"first-word": "10000"}, {"first-word": 0, "data": [1]*31},
                        {"first-word": 0, "sp": 27462}, {"first-word": 0, "channel": 3}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                configuration(invalid, "windows")

    def test_vendor_sc_binary_and_existing_control_notation(self):
        for control, expected in (("0", 0), ("1", 1), ("10", 2), ("11", 3), ("100", 4),
                                  ("101", 5), ("0010", 2), ("1000", 8), ("1010", 10),
                                  ("1011", 11), ("1100", 12), ("12", 12), (10, 10), ("0xA", 10),
                                  ("0b1010", 10), ("DATA_RT_RT_BRCST", 10)):
            with self.subTest(control=control):
                self.assertEqual(configuration({"control": control}, "windows")["control"], expected)
        for control in ("110", "0110", "10000", "CX_CONT"):
            with self.subTest(control=control), self.assertRaises(ValueError):
                configuration({"control": control}, "windows")

    def test_pause_is_after_completion_and_count_is_exact(self):
        with Controller(backend="demo") as c:
            clock = Clock()
            c.generator.clock = clock
            c.execute("generator-start", first_word="083F", fill="AAAA", channel=2, sp=10000, count=2)
            self.assertEqual(c.backend.bus, 1)
            self.assertEqual(c.generator.started, 1)
            clock.advance(0.1)
            c.poll()
            self.assertEqual(c.generator.completed, 1)
            clock.advance(0.009)
            c.poll()
            self.assertEqual(c.generator.started, 1)
            clock.advance(0.0011)
            c.poll()
            self.assertEqual(c.generator.started, 2)
            c.poll()
            self.assertFalse(c.generator.running)
            self.assertEqual(c.generator.completed, 2)
            self.assertEqual(c.generator.stop_reason, "count-complete")

    def test_bf_addresses_write_command_and_all_32_data_words(self):
        with Controller(backend="demo") as c:
            c.execute("bcreset")
            c.execute("bcdefbase", base=0)
            c.execute("bcputw", addr=0, data=0xFFFF)
            c.execute("bcputw", addr=34, data=0xBEEF)
            with patch.object(c.backend, "execute", wraps=c.backend.execute) as sdk:
                c.execute("generator-start", first_word="0820", fill="AAAA", count=1)
                c.poll()
                self.assertEqual(sdk.call_args_list, [
                    call("bcreset", {}),
                    call("bcdefbase", {"base": 0}),
                    call("bcdefbus", {"bus": 0}),
                    call("bcputblk", {"addr": 0, "data": [0x0820]}),
                    call("bcputblk", {"addr": 1, "data": [0xAAAA]*32}),
                    call("bcstart", {"base": 0, "ctrl-code": 0}),
                ])
            memory = c.backend.memory[("bc", 0)]
            self.assertEqual(memory[0], 0x0820)
            self.assertEqual(memory[1:33], [0xAAAA]*32)
            self.assertEqual(memory[34], 0xBEEF)
            self.assertEqual(c.generator.config["buffer_address"], 0)
            self.assertEqual(c.generator.config["word0"], 0x0820)
            c.execute("generator-stop")
            c.execute("generator-start", first_word="0820", data=list(range(32)), count=1)
            self.assertEqual(memory[1:33], list(range(32)))
            self.assertEqual(memory[32], 31)

    def test_demo_uses_vendor_sc_word_offsets_and_preserves_selected_base(self):
        # Elcus tmkguide.pdf, figure 1. Use two data words for formats 1–3, 7 and 8.
        sentinel = 0xAAAA
        cases = (
            (0, [0x0822, 0x11, 0x22, sentinel], [0x0822, 0x11, 0x22, 0x0800]),
            (1, [0x0C22, sentinel, sentinel, sentinel], [0x0C22, 0x0800, 1, 2]),
            (2, [0x0822, 0x1422, sentinel, sentinel, sentinel, sentinel], [0x0822, 0x1422, 0x1000, 1, 2, 0x0800]),
            (3, [0x0C02, sentinel], [0x0C02, 0x0800]),
            (5, [0x0C10, sentinel, sentinel], [0x0C10, 0x0800, 1]),
            (4, [0x0811, 0x11, sentinel], [0x0811, 0x11, 0x0800]),
            (8, [0xF822, 0x11, 0x22, sentinel], [0xF822, 0x11, 0x22, sentinel]),
            (10, [0xF822, 0x1422, sentinel, sentinel, sentinel, sentinel], [0xF822, 0x1422, 0x1000, 1, 2, sentinel]),
            (11, [0xFC01, sentinel], [0xFC01, sentinel]),
            (12, [0xF811, 0x11, sentinel], [0xF811, 0x11, sentinel]),
        )
        with Controller(backend="demo") as c:
            c.execute("bcreset")
            for control, initial, result in cases:
                with self.subTest(control=control):
                    c.execute("bcdefbase", base=5)
                    c.execute("bcputblk", addr=0, data=initial)
                    c.execute("bcdefbase", base=0)
                    c.execute("bcstart", base=5, ctrl_code=control)
                    self.assertEqual(c.execute("bcgetbase"), 0)
                    self.assertEqual(c.execute("event"), {"interrupt": 1, "mode": 0, "data": [0, 0, 0]})
                    c.execute("bcdefbase", base=5)
                    self.assertEqual(c.execute("bcgetblk", addr=0, length=len(initial)), result)

    def test_rt_error_does_not_stop_generator(self):
        with Controller(backend="demo") as c:
            c.execute("generator-start", first_word=0, count=2, sp=0)
            c.backend.events.clear()
            c.backend.events.append({"interrupt": 2, "mode": 0, "data": [8, 0, 0]})
            c.poll()
            self.assertEqual(c.generator.exchange_errors, 1)
            self.assertTrue(c.generator.running)
            c.poll()
            c.poll()
            self.assertEqual(c.generator.started, 2)

    def test_close_stops_and_guards_other_modes(self):
        c = Controller(backend="demo").open()
        c.execute("generator-start", first_word=0)
        with self.assertRaises(DeviceError): c.execute("bcreset")
        with self.assertRaises(DeviceError): c.execute("stream-start")
        c.close()
        self.assertFalse(c.generator.running)
        self.assertEqual(c.generator.stop_reason, "connection-closed")

    def test_timeout_is_counted_and_loop_continues(self):
        with Controller(backend="demo") as c:
            clock = Clock()
            c.generator.clock = clock
            c.execute("generator-start", first_word=0, timeout=1, count=2, sp=10000)
            c.backend.events.clear()
            clock.advance(0.002)
            c.poll()
            self.assertEqual(c.generator.timeouts, 1)
            self.assertTrue(c.generator.running)
            completion = {"interrupt": 1, "mode": 0, "data": [0, 0, 0]}
            c.backend.events.append(completion)
            clock.advance(0.011)
            c.poll()
            self.assertEqual(c.generator.started, 2)
            c.backend.events.pop()
            c.poll()
            self.assertTrue(c.generator.running)
            self.assertEqual(c.generator.completed, 0)
            c.backend.events.append(completion)
            c.poll()
            self.assertEqual(c.generator.completed, 1)
            self.assertEqual(c.generator.stop_reason, "count-complete")

    def test_separate_process_generates_without_requests_and_accepts_stop(self):
        with Client(backend="demo", python=sys.executable) as c:
            result = c.execute("generator-start", first_word="1234", fill="AAAA", sp=10000)
            self.assertTrue(result["running"])
            time.sleep(0.065)
            status = c.execute("generator-status")
            self.assertGreaterEqual(status["started"], 2)
            stopped = c.execute("generator-stop")
            self.assertFalse(stopped["running"])
            before = stopped["started"]
            time.sleep(0.02)
            self.assertEqual(c.execute("generator-status")["started"], before)
            c.execute("bcreset")

    def test_gl_cli_alias(self):
        p = subprocess.run([sys.executable, str(ROOT/"main.py"), "--backend", "demo", "--json", "GL",
                            "--channel", "2", "--first-word", "1234", "--fill", "AAAA", "--sp", "10000", "--count", "3"],
                           capture_output=True, text=True, encoding="utf8", timeout=10)
        import json
        self.assertEqual(p.returncode, 0, p.stderr)
        result = json.loads(p.stdout)["result"]
        self.assertEqual(result["started"], 3)
        self.assertFalse(result["running"])
        self.assertEqual(result["config"]["buffer_address"], 0)
        self.assertEqual(len(result["config"]["data"]), 32)


if __name__ == "__main__": unittest.main()
