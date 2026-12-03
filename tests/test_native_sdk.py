"""Exercise the Elcus SDK boundary without opening an adapter."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ta1usb.model import CONSTANTS, DeviceError
from ta1usb.native import NativeBackend


class NativeSdkTests(unittest.TestCase):
    def setUp(self):
        self.backend = NativeBackend()
        self.backend.platform = "linux"
        self.backend.board = 0
        self.constants = CONSTANTS["linux"]

    def test_linux_event_uses_the_usb_payload_order(self):
        cases = [
            ("BC_MODE", 1, [0, 0, 0], [0, 0, 0]),
            ("BC_MODE", 2, [0x0100, 0x2800, 0x3000], [0x0100, 0x2800, 0x3000]),
            ("BC_MODE", 3, [0x0010, 0x2000, 0], [0x2000, 0x0010, 0]),
            ("BC_MODE", 4, [0x0010, 0, 0], [0x0010, 0, 0]),
            ("MT_MODE", 3, [0x0011, 0x2100, 0], [0x2100, 0x0011, 0]),
            ("MT_MODE", 4, [0x0011, 0, 0], [0x0011, 0, 0]),
            ("RT_MODE", 1, [0, 0x2822, 0], [0x2822, 0, 0]),
            ("RT_MODE", 2, [0x2800, 0, 0], [0x2800, 0, 0]),
            ("RT_MODE", 3, [0x2800, 0, 0], [0x2800, 0, 0]),
        ]
        for mode_name, interrupt, union_words, usb_words in cases:
            with self.subTest(mode=mode_name, interrupt=interrupt):
                mode = self.constants[mode_name]

                def sdk_call(symbol, _restype, _argtypes, args):
                    if symbol == "tmkwaitevents":
                        return 1
                    self.assertEqual(symbol, "tmkgetevd")
                    event = args[0]._obj
                    event.mode = mode
                    event.interrupt = interrupt
                    event.data[:] = union_words

                with patch.object(self.backend, "_call", side_effect=sdk_call):
                    self.assertEqual(self.backend.event(), {
                        "interrupt": interrupt, "mode": mode, "data": usb_words,
                    })

    def test_linux_event_mask_supports_index_31_and_rejects_32(self):
        self.backend.board = 31
        with patch.object(self.backend, "_call", side_effect=[-(1 << 31), None]) as sdk_call:
            self.backend.event()
        self.assertEqual(sdk_call.call_args_list[0].args[3], [-(1 << 31), 0])
        self.assertEqual(sdk_call.call_args_list[1].args[0], "tmkgetevd")
        self.backend.board = 32
        with patch.object(self.backend, "_call") as sdk_call:
            with self.assertRaisesRegex(DeviceError, "logical device index below 32"):
                self.backend.event()
            sdk_call.assert_not_called()

    def test_linux_stream_collects_records_and_preserves_overflow_flags(self):
        self.backend.streaming = True
        replies = iter([(0, [0x0400, 1, 2, 0x0820]), (0, [0x0400, 3, 4, 0x08A0]), (3, None)])

        def sdk_call(symbol, _restype, _argtypes, args):
            buffer, capacity, fill_flag, count = args
            self.assertEqual(symbol, "MT_GetMessage")
            self.assertEqual(len(buffer), capacity)
            self.assertEqual(capacity, 66)
            self.assertEqual(fill_flag, 1)
            status, raw = next(replies)
            if raw:
                buffer[:len(raw)] = raw
                count._obj.value = 1
            return status

        with patch.object(self.backend, "_call", side_effect=sdk_call):
            result = self.backend.stream_read()
        self.assertTrue(result["overflow_device"])
        self.assertTrue(result["overflow_driver"])
        self.assertEqual([message["raw"] for message in result["messages"]],
                         [[0x0400, 1, 2, 0x0820], [0x0400, 3, 4, 0x08A0]])

    def test_linux_stream_bounds_the_batch_with_messages_still_available(self):
        self.backend.streaming = True
        raw = [(63 << 10), 0, 0] + [0xAAAA] * 63

        def sdk_call(_symbol, _restype, _argtypes, args):
            buffer, _capacity, _fill_flag, count = args
            buffer[:] = raw
            count._obj.value = 1
            return 0

        with patch.object(self.backend, "_call", side_effect=sdk_call):
            result = self.backend.stream_read()
        self.assertEqual(len(result["messages"]), 65536 // len(raw))

    def test_windows_stream_reads_one_sdk_batch(self):
        self.backend.platform = "windows"
        self.backend.streaming = True

        def sdk_call(symbol, _restype, _argtypes, args):
            buffer, capacity, fill_flag, count = args
            self.assertEqual(symbol, "MonitorHwGetMessage_usb")
            self.assertEqual(len(buffer), capacity)
            self.assertEqual(capacity, 65536)
            self.assertEqual(fill_flag, 0)
            buffer[:8] = [0x0400, 1, 2, 0x0820, 0x0400, 3, 4, 0x08A0]
            count._obj.value = 2
            return 0

        with patch.object(self.backend, "_call", side_effect=sdk_call) as call:
            result = self.backend.stream_read()
        self.assertEqual(len(result["messages"]), 2)
        call.assert_called_once()

    def test_rtenable_treats_setter_return_as_status_and_preserves_query(self):
        def rtenable(enable):
            return {0: 0, 31: self.constants["RT_BAD_FUNC"] & 0xFFFF, 0xFFFF: 31}[enable]

        self.backend.lib = SimpleNamespace(rtenable=rtenable)
        self.assertEqual(self.backend.execute("rtenable", {"enable": self.constants["RT_ENABLE"]}), 0)
        with self.assertRaisesRegex(DeviceError, "rtenable:"):
            self.backend.execute("rtenable", {"enable": self.constants["RT_DISABLE"]})
        self.assertEqual(self.backend.execute("rtenable", {"enable": self.constants["RT_GET_ENABLE"]}),
                         self.constants["RT_DISABLE"])
