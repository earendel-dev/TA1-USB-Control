"""Simulate the device for development without a physical bus."""

from collections import deque
import sys
from .model import CATALOG, CONSTANTS, DeviceError, decode_monitor


class DemoBackend:
    def __init__(self, library=None):
        self.platform = "windows" if sys.platform == "win32" else "linux"
        self.board = None
        self.streaming = False
        self.mode = 0xFFFF
        self.rt_enabled = False
        self.base = self.page = self.subaddr = self.direction = self.bus = self.address = 0
        self.values = {}
        self.memory = {}
        self.events = deque()
        self.counter = 0

    def open(self, device):
        if device != 0:
            raise DeviceError("Demo mode only provides device 0")
        self.board = device

    def execute(self, command, params):
        name = CATALOG[command].get("alias", command)
        if name in ("bcreset", "rtreset", "mtreset"):
            self.rt_enabled = self.rt_enabled and self.mode == 0x80 and name == "rtreset"
            self.mode = {"bcreset": 0, "rtreset": 0x80, "mtreset": 0x100}[name]
            self.base = self.page = self.subaddr = self.direction = 0
            if name == "bcreset":
                self.bus = CONSTANTS[self.platform]["BUS_A"]
            self.events.clear()
            return 0
        if name == "tmkgetmode": return self.mode
        if name == "tmkgethwver": return 0x0107
        if name == "tmkreadsn": return 123456
        if name == "bcgetmaxbase": return 1023
        if name == "rtgetmaxpage": return 15
        if name == "tmkgetdac": return {"value": self.values.get("tmkdefdac", 0), "mode": 0}
        attrs = {"bcdefbase": "base", "bcgetbase": "base", "bcdefbus": "bus", "bcgetbus": "bus",
                 "rtdefpage": "page", "rtgetpage": "page", "rtdefpagepc": "page", "rtgetpagepc": "page",
                 "rtdefpagebus": "page", "rtgetpagebus": "page", "rtdefaddress": "address", "rtgetaddress": "address"}
        if name in attrs:
            if params:
                setattr(self, attrs[name], next(iter(params.values())))
                if name == "rtdefaddress":
                    self.rt_enabled = True
                return 0
            return getattr(self, attrs[name])
        if name == "rtenable":
            constants = CONSTANTS[self.platform]
            request = params["enable"]
            if request == constants["RT_GET_ENABLE"]:
                return constants["RT_ENABLE"] if self.rt_enabled else constants["RT_DISABLE"]
            if request not in (constants["RT_ENABLE"], constants["RT_DISABLE"]):
                raise DeviceError("rtenable: invalid enable value")
            self.rt_enabled = request == constants["RT_ENABLE"]
            return 0
        if name == "rtdefsubaddr":
            self.direction, self.subaddr = params["dir"], params["sub-addr"]
            return None
        if name == "rtgetsubaddr": return self.direction | self.subaddr
        if name[:2] in ("bc", "rt") and any(v in name for v in ("putw", "getw", "putblk", "getblk")):
            key = (name[:2], self.base if name.startswith("bc") else (self.page, self.direction, self.subaddr))
            memory = self.memory.setdefault(key, [0]*64)
            addr = params["addr"]
            if "putblk" in name:
                memory[addr:addr+len(params["data"])] = params["data"]
                return None
            if "getblk" in name: return memory[addr:addr+params["length"]]
            if "putw" in name:
                memory[addr] = params["data"]
                return None
            return memory[addr]
        if name == "bcstart":
            return self._start_bc(params["base"], params["ctrl-code"])
        if name == "bcstartx":
            raise DeviceError("Demo mode supports standalone BC exchanges with bcstart")
        if name == "bcgetstate": return self.base
        if name == "bcgetansw": return 0
        if name in ("rtgetflags", "rtputflags"):
            key = ("flags", params["dir"], params["flag-min"], params["flag-max"])
            if name == "rtputflags":
                self.values[key] = list(params["data"])
                return None
            return self.values.get(key, [0]*(params["flag-max"]-params["flag-min"]+1))
        if params:
            self.values[name] = next(iter(params.values()))
        if "get" in name:
            return self.values.get(name.replace("get", "def", 1), 0)
        return None if CATALOG[command]["return"] == "void" else 0

    def _start_bc(self, base, control):
        # Elcus tmkguide.pdf, figure 1, gives the word offsets for each SC format.
        constants = CONSTANTS[self.platform]
        control &= constants["CX_CC_MASK"]
        memory = self.memory.setdefault(("bc", base), [0]*64)
        status = memory[0] & constants["ADDRESS_MASK"]
        length = (memory[0] & constants["NWORDS_MASK"]) or 32
        if control == constants["DATA_BC_RT"]:
            memory[1 + length] = status
        elif control == constants["DATA_RT_BC"]:
            memory[1] = status
            memory[2:2 + length] = range(1, length + 1)
        elif control in (constants["DATA_RT_RT"], constants["DATA_RT_RT_BRCST"]):
            memory[2] = memory[1] & constants["ADDRESS_MASK"]
            memory[3:3 + length] = range(1, length + 1)
            if control == constants["DATA_RT_RT"]:
                memory[3 + length] = status
        elif control in (constants["CTRL_C_A"], constants["CTRL_C_AD"]):
            memory[1] = status
            if control == constants["CTRL_C_AD"]:
                memory[2] = 1
        elif control == constants["CTRL_CD_A"]:
            memory[2] = status
        elif control not in (constants["DATA_BC_RT_BRCST"], constants["CTRL_C_BRCST"], constants["CTRL_CD_BRCST"]):
            raise DeviceError(f"Unsupported BC format 0x{control:02X} in demo mode")
        self.events.append({"interrupt": 1, "mode": 0, "data": [0, 0, 0]})
        return 0

    def event(self):
        return self.events.popleft() if self.events else {"interrupt": 0, "mode": self.mode, "data": [0, 0, 0]}

    def stream_start(self, buffer_bytes):
        if self.streaming: raise DeviceError("The streaming monitor is already running")
        self.execute("mtreset", {})
        self.streaming = True

    def stream_read(self):
        if not self.streaming: raise DeviceError("Run stream-start first")
        self.counter = (self.counter + 1) & 0xFFFFFFFF
        data = [0x0822, self.counter & 0xFFFF, 0x55AA, 0x0800]
        raw = [(len(data) << 10), self.counter >> 16, self.counter & 0xFFFF, *data]
        return {"overflow_device": False, "overflow_driver": False,
                "messages": decode_monitor(raw, 1)}

    def stream_stop(self):
        if self.streaming and self.platform == "linux":
            self.execute("bcreset", {})
        self.streaming = False

    def close(self):
        self.stream_stop()
        self.board = None
