"""Call the ELCUS Windows DLLs and Linux ltmk API directly through ctypes."""

import ctypes as C
import os
import sys
from pathlib import Path
from .logging_config import trace
from .model import ROOT, CATALOG, CONSTANTS, DeviceError, decode_monitor

U16, U32, I32, PTR = C.c_uint16, C.c_uint32, C.c_int32, C.c_void_p
TYPES = {"u16": U16, "u32": U32, "i32": I32, "void": None}


class WinEvent(C.Structure):
    _fields_ = [("interrupt", I32), ("empty", U32), ("mode", U32),
                ("data", U32 * 3), ("empty1", U32), ("empty2", U32)]


class LinuxEvent(C.Structure):
    _fields_ = [("interrupt", I32), ("mode", U16), ("data", U16 * 3)]


class Config(C.Structure):
    _fields_ = [("type", C.c_int16), ("name", C.c_char * 10),
                ("ports1", U16), ("ports2", U16), ("irq1", U16), ("irq2", U16), ("delay", U16)]


def kernel32():
    api = C.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = [C.c_wchar_p, U32, U32, PTR, U32, U32, PTR]
    api.CreateFileW.restype = PTR
    api.CloseHandle.argtypes = [PTR]
    api.CloseHandle.restype = I32
    api.CreateEventW.argtypes = [PTR, I32, I32, C.c_wchar_p]
    api.CreateEventW.restype = PTR
    api.DeviceIoControl.argtypes = [PTR, U32, PTR, U32, PTR, U32, C.POINTER(U32), PTR]
    api.DeviceIoControl.restype = I32
    return api


def discover():
    """Find USB devices without resetting them or changing their operating mode."""
    result = []
    if sys.platform == "win32":
        api = kernel32()
        for index in range(8):
            path = rf"\\.\EZUSB-{index}"
            handle = api.CreateFileW(path, 0xC0000000, 0, None, 3, 0, None)
            if handle == C.c_void_p(-1).value:
                error = C.get_last_error()
                if error not in (2, 3):
                    result.append({"device": index, "path": path, "available": False, "os_error": error})
                continue
            try:
                version, returned = (U16 * 3)(), U32()
                ok = api.DeviceIoControl(handle, 0x222074, None, 0, version, 6, C.byref(returned), None)
                result.append({"device": index, "path": path, "available": True,
                               "driver_version": list(version) if ok else None})
            finally:
                api.CloseHandle(handle)
    elif sys.platform.startswith("linux"):
        for p in sorted(Path("/dev").glob("tmk1553busb[0-7]")):
            result.append({"usb_index": int(p.name[-1]), "path": str(p),
                           "available": os.access(p, os.R_OK),
                           "note": "The --device option uses the SDK index, which can differ when PCI boards are present."})
    else:
        raise DeviceError("Supported platforms are Windows 10 and Linux")
    trace("Device discovery", devices=result)
    return result


class NativeBackend:
    """Use one instance per connection from a single thread."""

    def __init__(self, library=None):
        self.platform = "windows" if sys.platform == "win32" else "linux"
        if self.platform == "linux" and not sys.platform.startswith("linux"):
            raise DeviceError("Unsupported operating system")
        self.library_override = Path(library).resolve() if library else None
        self.lib = None
        self.board = None
        self.streaming = False
        self.event_handle = None
        self.irq_handle = None
        self.device_handle = None
        self.companion = None
        self.directory_handle = None
        self.error = None
        self.opened = False

    def _load(self):
        if self.lib is not None:
            return
        if self.platform == "windows":
            bits = C.sizeof(PTR) * 8
            folder = ROOT / f"vendor/sdk/ta1-usb_disk/Windows/INCLUDE/dll{bits}"
            path = self.library_override or folder / "USB_TA_DRV.dll"
            self.directory_handle = os.add_dll_directory(str(path.parent))
        else:
            path = self.library_override or ROOT / "native/linux/libta1usb.so"
        if not path.is_file():
            raise DeviceError(f"Library not found: {path}. On Linux, run scripts/build_linux_sdk.sh on the target system")
        try:
            # The SDK uses the __cdecl calling convention. DWORD is 32 bits on all platforms.
            if self.platform == "windows":
                companion = path.parent / "USB_TA_VC2.dll"
                self.companion = C.CDLL(str(companion), use_last_error=True)
            self.lib = C.CDLL(str(path), use_errno=True, use_last_error=True)
        except OSError as exc:
            raise DeviceError(f"Could not load {path}: {exc}. Check the TA1-USB driver and match the DLL architecture to Python") from exc
        try:
            self.error = I32.in_dll(self.lib, "tmkError")
        except ValueError as exc:
            raise DeviceError("The SDK does not export tmkError. Build the Linux library with -DUSE_TMK_ERROR") from exc
        trace("Library loaded", path=str(path), platform=self.platform, pointer_bits=C.sizeof(PTR)*8)

    def _call(self, symbol, restype, argtypes=(), args=(), status=False, allow_errno=False):
        try:
            function = getattr(self.lib, symbol)
        except AttributeError as exc:
            raise DeviceError(f"The library does not export {symbol}") from exc
        function.restype, function.argtypes = restype, list(argtypes)
        if self.error is not None:
            self.error.value = 0
        C.set_errno(0)
        C.set_last_error(0) if sys.platform == "win32" else None
        # The service layer logs the data words for buffer arguments.
        trace("SDK call", symbol=symbol, args=[a if isinstance(a, (int, str, type(None))) else type(a).__name__ for a in args])
        result = function(*args)
        error = self.error.value if self.error is not None else 0
        errno = C.get_errno()
        trace("SDK return", symbol=symbol, result=result, tmk_error=error, errno=errno)
        if error or (status and result != 0) or (errno and self.platform == "linux" and not allow_errno):
            code = error or (result if result is not None else errno)
            names = [name for name, val in CONSTANTS[self.platform].items() if val == (code & 0xFFFFFFFF) and ("BAD" in name or "ERROR" in name)]
            raise DeviceError(f"{symbol}: {','.join(names) or 'SDK error'} 0x{code & 0xFFFFFFFF:08X}, errno={errno}")
        return result

    def _symbol(self, command):
        return command + "_usb" if self.platform == "windows" else command

    def open(self, device):
        self._load()
        if self.platform == "windows":
            api = kernel32()
            self.device_handle = api.CreateFileW(rf"\\.\EZUSB-{device}", 0xC0000000, 0, None, 3, 0, None)
            if self.device_handle == C.c_void_p(-1).value:
                self.device_handle = None
                raise DeviceError(f"Could not open EZUSB-{device}: Windows error {C.get_last_error()}")
            try:
                version, returned = (U16 * 3)(), U32()
                if not api.DeviceIoControl(self.device_handle, 0x222074, None, 0, version, 6, C.byref(returned), None):
                    raise DeviceError(f"Could not query the driver version: Windows error {C.get_last_error()}")
                if tuple(version[:2]) < (2, 1):
                    raise DeviceError(f"EZUSB driver 2.1 or later is required. Detected version: {list(version)}")
                # Register the process before configuring USB, following the vendor's WDMTMKv2.cpp.
                words_in, words_out = (U16 * 1)(), (U16 * 1)()
                if not api.DeviceIoControl(self.device_handle, 0x222088, words_in, 2, words_out, 2, C.byref(returned), None):
                    raise DeviceError(f"Could not register the process with the driver: Windows error {C.get_last_error()}")
                self._call("tmkconfig_usb", I32, [I32]*4, [device, 9, 0, 0], status=True)
                self.board = device
                self._call("tmkselect_usb", I32, [I32], [device], status=True)
                self.irq_handle = api.CreateEventW(None, 0, 0, None)
                if not self.irq_handle:
                    raise DeviceError("Could not create the interrupt event")
                self._call("tmkdefevent_usb", None, [PTR], [self.irq_handle])
            except Exception:
                self.close()
                raise
        else:
            self._call("TmkOpen", I32, status=True, allow_errno=True)
            self.opened = True
            try:
                self._call("tmkconfig", I32, [I32], [device], status=True)
                self.board = device
                self._call("tmkselect", I32, [I32], [device], status=True)
                config = Config()
                self._call("tmkgetinfo", None, [C.POINTER(Config)], [C.byref(config)])
                if b"USB" not in config.name.upper():
                    raise DeviceError("The selected SDK device is not a TA1-USB")
            except Exception:
                self.close()
                raise

    def execute(self, command, params):
        spec = CATALOG[command]
        canonical = spec.get("alias", command)
        if self.platform == "linux" and not spec["linux"]:
            raise DeviceError(f"The vendor's Linux SDK does not support {command}")
        if self.platform == "linux" and spec.get("linux_usb") is False:
            raise DeviceError(f"{command}: the vendor's Linux SDK does not support this function on USB devices")
        symbol = self._symbol(canonical)
        special = spec.get("special")
        if special == "block":
            write = "put" in canonical
            length = len(params["data"]) if write else params["length"]
            buffer = (U16 * length)(*(params["data"] if write else []))
            self._call(symbol, None, [U16, PTR, U16], [params["addr"], buffer, length])
            return None if write else list(buffer)
        if special == "flags":
            write = "put" in canonical
            count = max(0, params["flag-max"] - params["flag-min"] + 1)
            if count == 0:
                return None if write else []
            buffer = (U16 * count)(*(params["data"] if write else []))
            self._call(symbol, None, [PTR, U16, U16, U16],
                       [buffer, params["dir"], params["flag-min"], params["flag-max"]])
            return None if write else list(buffer)
        if special == "dac":
            value, mode = I32(), I32()
            self._call(symbol, I32, [C.POINTER(I32)]*2, [C.byref(value), C.byref(mode)], status=True)
            return {"value": value.value, "mode": mode.value}
        return_type = spec.get("linux_return", spec["return"]) if self.platform == "linux" else spec["return"]
        status = spec["return"] == "i32" and canonical != "tmkreadsn"
        if canonical == "rtenable":
            status = params["enable"] != CONSTANTS[self.platform]["RT_GET_ENABLE"]
        return self._call(symbol, TYPES[return_type], [TYPES[p["type"]] for p in spec["params"]],
                          [params[p["name"]] for p in spec["params"]], status=status)

    def event(self):
        if self.platform == "windows":
            event = WinEvent()
            # WDMTMKv2.cpp reads the interrupt and payload from TListEvD.
            self._call("Read_DLL_EvD_usb", I32, [C.POINTER(WinEvent)], [C.byref(event)])
            data = list(event.data)
        else:
            constants = CONSTANTS["linux"]
            event = LinuxEvent()
            if self.board >= 32:
                raise DeviceError("SDK event polling uses a 32-bit mask and requires a logical device index below 32")
            device_mask = 1 << self.board
            mask = self._call("tmkwaitevents", I32, [I32, I32], [I32(device_mask).value, 0])
            if not mask & device_mask:
                return {"interrupt": 0, "mode": constants["UNDEFINED_MODE"], "data": [0, 0, 0]}
            self._call("tmkgetevd", None, [C.POINTER(LinuxEvent)], [C.byref(event)])
            data = list(event.data)
            # ltmk.c fills the TTmkEventData union. Restore the TListEvD payload order.
            if event.interrupt == 3 and event.mode in (constants["BC_MODE"], constants["MT_MODE"]):
                data[0], data[1] = data[1], data[0]
            elif event.interrupt == 1 and event.mode == constants["RT_MODE"]:
                data[0], data[1] = data[1], 0
        return {"interrupt": event.interrupt, "mode": event.mode, "data": data}

    def stream_start(self, buffer_bytes):
        if self.streaming:
            raise DeviceError("The streaming monitor is already running")
        if self.platform == "windows":
            api = kernel32()
            self.event_handle = api.CreateEventW(None, 0, 0, None)
            if not self.event_handle:
                raise DeviceError("Could not create the Windows monitor event")
            try:
                self._call("MonitorHwStart_usb", U32, [U32, PTR], [buffer_bytes, self.event_handle], status=True)
            except Exception:
                api.CloseHandle(self.event_handle)
                self.event_handle = None
                raise
        else:
            self._call("MT_Start", I32, [U32], [buffer_bytes], status=True)
        self.streaming = True

    def stream_read(self):
        if not self.streaming:
            raise DeviceError("Run stream-start first")
        capacity = 65536
        if self.platform == "windows":
            code, messages = self._stream_read((U16 * capacity)(), fill=0)
        else:
            # Linux 1.09m batches can miscount the available words at the
            # end of a buffer. FillFlag=TRUE reads one documented record.
            buffer = (U16 * (3 + 0x3F))()
            code, messages = 0, []
            while capacity >= len(buffer):
                code, records = self._stream_read(buffer, fill=1)
                if records:
                    messages.extend(records)
                    capacity -= len(records[0]["raw"])
                if code or not records:
                    break
        return {"overflow_device": bool(code & 1), "overflow_driver": bool(code & 2), "messages": messages}

    def _stream_read(self, buffer, fill):
        count = U32()
        symbol = "MonitorHwGetMessage_usb" if self.platform == "windows" else "MT_GetMessage"
        code = self._call(symbol, U32 if self.platform == "windows" else I32,
                          [C.POINTER(U16), U32, I32, C.POINTER(U32)], [buffer, len(buffer), fill, C.byref(count)])
        if code not in (0, 1, 2, 3):
            raise DeviceError(f"{symbol}: error 0x{code & 0xFFFFFFFF:08X}")
        if fill and count.value > 1:
            raise DeviceError(f"{symbol}: expected at most one monitor record")
        return code, decode_monitor(buffer, count.value)

    def stream_stop(self):
        if not self.streaming:
            return
        symbol = "MonitorHwStop_usb" if self.platform == "windows" else "MT_Stop"
        try:
            self._call(symbol, U32 if self.platform == "windows" else I32, status=True)
        finally:
            self.streaming = False
            if self.event_handle:
                kernel32().CloseHandle(self.event_handle)
                self.event_handle = None

    def close(self):
        try:
            self.stream_stop()
        finally:
            try:
                if self.device_handle:
                    kernel32().CloseHandle(self.device_handle)
                    self.device_handle = None
                if self.board is not None:
                    self._call(self._symbol("tmkdone"), I32, [I32], [self.board], status=True)
            finally:
                self.board = None
                if self.irq_handle:
                    kernel32().CloseHandle(self.irq_handle)
                    self.irq_handle = None
                if self.opened:
                    self._call("TmkClose", None)
                    self.opened = False
        # Keep the DLL loaded until process exit because the SDK owns worker threads.
