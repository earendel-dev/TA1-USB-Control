"""Check validation, exchanges, JSON Lines IPC, and the ABI without physical hardware."""

import ctypes
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from ta1usb import Client, RemoteError
from ta1usb.cli import parser
from ta1usb.model import ROOT, CATALOG, DeviceError, decode_monitor, number, validate
from ta1usb.native import NativeBackend, WinEvent, LinuxEvent, Config
from ta1usb.service import Controller


class ValidationTests(unittest.TestCase):
    def test_constants_and_rejection(self):
        self.assertEqual(number("DATA_RT_BC|CX_BUS_B", "windows"), 33)
        self.assertEqual(number("010"), 10)
        with self.assertRaises(ValueError): number("__import__('os').system('exit')")
        with self.assertRaises(ValueError): number(True)

    def test_bounds_before_driver(self):
        for name, params in [("rtdefaddress", {"address": 31}), ("bcgetw", {"addr": 64}),
                             ("rtgetblk", {"addr": 31, "length": 2}),
                             ("bcputblk", {"addr": 63, "data": [1, 2]}),
                             ("bcputw", {"addr": 0, "data": -1})]:
            with self.subTest(name=name), self.assertRaises(ValueError): validate(name, params)

    def test_os_specific_constants(self):
        self.assertEqual(number("TIMER_32BIT", "windows"), 0x400)
        self.assertEqual(number("TIMER_32BIT", "linux"), 0x2400)

    def test_monitor_parser(self):
        result = decode_monitor([2 << 10, 1, 2, 0x1234, 0x5678], 1)
        self.assertEqual(result[0]["timer"], 65538)
        self.assertEqual(result[0]["data"], [0x1234, 0x5678])
        with self.assertRaises(DeviceError): decode_monitor([63 << 10, 0, 0], 1)

    def test_documented_empty_blocks_and_flag_subaddresses(self):
        args = parser().parse_args(["bcputblk", "--addr", "0", "--data"])
        self.assertEqual(args.data, [])
        for name in ("bcgetblk", "rtgetblk"):
            self.assertEqual(validate(name, {"addr": 0, "length": 0})["length"], 0)
        self.assertEqual(validate("bcputblk", {"addr": 0, "data": []})["data"], [])
        for subaddress in (0, 31):
            with self.assertRaises(ValueError):
                validate("rtdefsubaddr", {"dir": 0, "sub-addr": subaddress})
            with self.assertRaises(ValueError):
                validate("rtgetflags", {"dir": 0, "flag-min": subaddress, "flag-max": subaddress})
        with Controller(backend="demo") as c:
            self.assertEqual(c.execute("rtgetflags", dir=0, flag_min=5, flag_max=4), [])


class ServiceTests(unittest.TestCase):
    def test_rt_config_disables_inherited_hardware_bit_mode(self):
        with Controller(backend="demo") as c:
            c.execute("rtdefmode", mode="RT_HBIT_MODE")
            c.execute("rt-config", address=1, subaddress=1, data=[123])
            self.assertEqual(c.execute("rtgetmode"), 0)
            self.assertEqual(c.execute("rtgetblk", addr=0, length=1), [123])

    def test_rt_config_loads_data_before_enabling_a_new_address(self):
        with Controller(backend="demo") as c:
            c.execute("rt-config", address=1, subaddress=1, data=[123])
            self.assertEqual(c.execute("rtenable", enable="RT_GET_ENABLE"), 0)
            original = c.backend.execute

            def execute(command, params):
                if command in ("rtreset", "rtputblk", "rtdefaddress"):
                    self.assertFalse(c.backend.rt_enabled)
                if command == "rtdefaddress":
                    self.assertEqual(original("rtgetblk", {"addr": 0, "length": 2}), [456, 789])
                return original(command, params)

            with patch.object(c.backend, "execute", side_effect=execute):
                c.execute("rt-config", address=2, subaddress=2, direction="transmit", data=[456, 789])
            self.assertEqual(c.execute("rtgetaddress"), 2)
            self.assertEqual(c.execute("rtenable", enable="RT_GET_ENABLE"), 0)

    def test_rt_config_enters_from_bus_controller_and_monitor_modes(self):
        with Controller(backend="demo") as c:
            for mode in ("bcreset", "mtreset", "stream-start"):
                with self.subTest(mode=mode):
                    c.execute("rt-config", address=1, subaddress=1, data=[123])
                    c.execute(mode)
                    if mode == "stream-start":
                        c.execute("stream-stop")
                    with patch.object(c.backend, "execute", wraps=c.backend.execute) as sdk:
                        c.execute("rt-config", address=2, subaddress=2, data=[456])
                    self.assertEqual([call.args[0] for call in sdk.call_args_list][:2],
                                     ["tmkgetmode", "rtreset"])
                    self.assertEqual(c.execute("rtgetaddress"), 2)
                    self.assertEqual(c.execute("rtgetblk", addr=0, length=1), [456])
                    self.assertEqual(c.execute("rtenable", enable="RT_GET_ENABLE"), 0)

    def test_capture_count_limits_a_batch_of_messages(self):
        from ta1usb.cli import main
        with Controller(backend="demo") as c:
            original = c.backend.stream_read
            def batch():
                item = original()
                item["messages"] *= 5
                return item
            c.backend.stream_read = batch
            output = io.StringIO()
            with patch("ta1usb.cli.Controller", return_value=c), contextlib.redirect_stdout(output):
                code = main(["--backend", "demo", "capture", "--count", "2"])
            self.assertEqual(code, 0)
            rows = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual(sum(row.get("event") == "message" for row in rows), 2)

    def test_session_keeps_state(self):
        with Controller(backend="demo") as c:
            c.execute("rtreset")
            c.execute("rtdefaddress", address=5)
            self.assertEqual(c.execute("rtgetaddress"), 5)
            c.execute("rtdefsubaddr", dir="RT_TRANSMIT", sub_addr=1)
            c.execute("rtputblk", addr=0, data=[1, 65535])
            self.assertEqual(c.execute("rtgetblk", addr=0, length=2), [1, 65535])

    def test_exchange_32_words_and_broadcast(self):
        with Controller(backend="demo") as c:
            with patch.object(c.backend, "execute", wraps=c.backend.execute) as sdk:
                result = c.execute("bc-send", address=31, subaddress=2, data=list(range(32)))
                self.assertEqual(result["command_word"] & 31, 0)
                self.assertIsNone(result["status_word"])
                result = c.execute("bc-receive", address=5, subaddress=1, length=4, bus="B")
            self.assertEqual(result["status_word"], 5 << 11)
            self.assertEqual(result["data"], [1, 2, 3, 4])
            self.assertNotIn("bcstop", [call.args[0] for call in sdk.call_args_list])
            with self.assertRaises(ValueError): c.execute("bc-receive", address=31, subaddress=1, length=4)

    def test_stream_lifecycle(self):
        with Controller(backend="demo") as c:
            c.execute("stream-start")
            c.backend.counter = 0xFFFF
            message, = c.execute("stream-read")["messages"]
            self.assertEqual(message["raw"], [4 << 10, 1, 0, 0x0822, 0, 0x55AA, 0x0800])
            self.assertEqual(message["timer"], 0x10000)
            with self.assertRaises(DeviceError): c.execute("bcreset")
            c.execute("stream-stop")
            if c.backend.platform == "linux":
                self.assertEqual(c.execute("tmkgetmode"), number("BC_MODE", "linux"))
            c.execute("bcreset")
            c.execute("bcdefbus", bus="BUS_B")
            c.execute("bcreset")
            self.assertEqual(c.execute("bcgetbus"), number("BUS_A", c.backend.platform))
        self.assertFalse(c.connected)

    def test_timeout_resets_the_bus_controller(self):
        with Controller(backend="demo") as c:
            c.backend.event = lambda: {"interrupt": 0, "mode": 0, "data": [0, 0, 0]}
            with patch.object(c.backend, "execute", wraps=c.backend.execute) as sdk:
                with self.assertRaisesRegex(DeviceError, "No exchange completion event"):
                    c.execute("bc-send", address=1, subaddress=1, data=[1], timeout=1)
            self.assertEqual(sdk.call_args.args, ("bcreset", {}))

    def test_failed_exchange_start_resets_the_bus_controller(self):
        with Controller(backend="demo") as c:
            original = c.backend.execute

            def execute(command, params):
                result = original(command, params)
                if command == "bcstart":
                    raise DeviceError("BC start failed after acceptance")
                return result

            with patch.object(c.backend, "execute", side_effect=execute) as sdk:
                with self.assertRaisesRegex(DeviceError, "BC start failed after acceptance"):
                    c.execute("bc-send", address=1, subaddress=1, data=[1])
            self.assertEqual(sdk.call_args.args, ("bcreset", {}))
            self.assertEqual(c.execute("event")["interrupt"], 0)
            self.assertEqual(c.execute("bc-send", address=1, subaddress=1, data=[1])["status_word"], 0x800)


class ProcessTests(unittest.TestCase):
    def test_python_client_persistent_and_recovery_after_error(self):
        with Client(backend="demo", python=sys.executable) as c:
            c.execute("rtreset")
            c.execute("rtdefaddress", address=8)
            self.assertEqual(c.execute("rtgetaddress"), 8)
            with self.assertRaises(RemoteError): c.execute("rtdefaddress", address=31)
            self.assertEqual(c.execute("rtgetaddress"), 8)
            process = c.process
        self.assertIsNotNone(process.poll())

    def test_worker_lifecycle(self):
        with Client(backend="demo", python=sys.executable) as c:
            worker = c.process
            worker.kill()
            worker.wait(timeout=5)
            with self.assertRaises(RemoteError):
                c.execute("info")
            self.assertIsNone(c.process)
            self.assertTrue(worker.stdin.closed)
            self.assertTrue(worker.stdout.closed)
            self.assertEqual(c.execute("info")["backend"], "demo")

    def test_protocol_bad_json_and_eof(self):
        p = subprocess.run([sys.executable, str(ROOT/"main.py"), "--backend", "demo", "session"],
                           input='broken\n{"id":2,"command":"info"}\n', text=True,
                           encoding="utf8", capture_output=True, timeout=10)
        rows = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(rows[0]["event"], "ready")
        self.assertFalse(rows[1]["ok"])
        self.assertTrue(rows[2]["ok"])

    def test_complete_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"session.log"
            with Client(backend="demo", log_file=path, python=sys.executable) as c:
                c.execute("bc-send", address=1, subaddress=1, data=[0x1234, 0xABCD])
            rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
            self.assertTrue(any(r["details"].get("params", {}).get("data") == [4660, 43981] for r in rows))
            self.assertTrue(any(r["event"] == "Connection closed" for r in rows))


class AbiTests(unittest.TestCase):
    def test_windows_open_registration_and_release_order(self):
        calls = []
        class Kernel:
            def CreateFileW(self, *args): calls.append("CreateFile"); return 101
            def DeviceIoControl(self, handle, code, incoming, incoming_size, outgoing, outgoing_size, returned, extra):
                calls.append(code)
                if code == 0x222074: outgoing[0], outgoing[1] = 2, 1
                return 1
            def CreateEventW(self, *args): calls.append("CreateEvent"); return 102
            def CloseHandle(self, handle): calls.append(("CloseHandle", handle)); return 1
        backend = NativeBackend()
        backend.platform = "windows"
        backend._load = lambda: None
        backend._call = lambda symbol, *args, **kwargs: calls.append(symbol) or 0
        with patch("ta1usb.native.kernel32", return_value=Kernel()):
            backend.open(0)
            backend.close()
        self.assertLess(calls.index(0x222088), calls.index("tmkconfig_usb"))
        self.assertIn("tmkdefevent_usb", calls)
        self.assertLess(calls.index(("CloseHandle", 101)), calls.index("tmkdone_usb"))
        self.assertIn(("CloseHandle", 102), calls)

    def test_fixed_size_structures(self):
        self.assertEqual(ctypes.sizeof(WinEvent), 32)
        self.assertEqual(ctypes.sizeof(LinuxEvent), 12)
        self.assertEqual(ctypes.sizeof(Config), 22)

    def test_native_ctypes_marshalling_without_hardware(self):
        class Function:
            def __init__(self): self.calls = []
            def __call__(self, *args):
                self.calls.append(args)
                if len(args) == 3:
                    buf = ctypes.cast(args[1], ctypes.POINTER(ctypes.c_uint16))
                    for i in range(args[2]): buf[i] = 100 + i
        b = NativeBackend()
        function = Function()
        class Library: pass
        b.lib = Library()
        b.platform = "windows"
        b.lib.bcgetblk_usb = function
        result = b.execute("bcgetblk", {"addr": 2, "length": 3})
        self.assertEqual(result, [100, 101, 102])
        self.assertEqual(function.argtypes, [ctypes.c_uint16, ctypes.c_void_p, ctypes.c_uint16])
        b.lib.tmkgettimerl_usb = function
        b.execute("tmkgettimerl", {})
        self.assertIs(function.restype, ctypes.c_uint32)
        b.platform = "linux"
        b.lib.tmkgettimerl = function
        b.execute("tmkgettimerl", {})
        self.assertIs(function.restype, ctypes.c_uint16)
        for command in ("tmkswtimer", "tmkgetswtimer", "tmkgetevtime"):
            with self.assertRaisesRegex(DeviceError, "USB"):
                b.execute(command, {})


if __name__ == "__main__": unittest.main()
