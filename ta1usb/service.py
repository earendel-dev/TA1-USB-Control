"""Run the same SDK commands and higher-level operations from the CLI, GUI and Python API."""

import time
from .demo import DemoBackend
from .native import NativeBackend, discover
from .model import CATALOG, DeviceError, bounded, number, validate, words
from .logging_config import trace, LOGGER
from .generator import SignalGenerator

OPERATIONS = {
    "generator-start": ("GL: repeat BF 0 0 and BF 1 32 using the default SC=0000", ["channel", "first-word", "fill", "data", "sp", "count", "control", "timeout"]),
    "generator-status": ("Read GL generator status and statistics", []),
    "generator-stop": ("Stop the GL generator", []),
    "info": ("Read the device mode, hardware version and serial number", []),
    "event": ("Read one SDK event", []),
    "bc-send": ("Send words from the bus controller to a remote terminal and wait for completion", ["address", "subaddress", "data", "bus", "timeout"]),
    "bc-receive": ("Request words from a remote terminal and wait for completion", ["address", "subaddress", "length", "bus", "timeout"]),
    "rt-config": ("Configure and enable a remote terminal for this connection", ["address", "subaddress", "direction", "data"]),
    "stream-start": ("Start the hardware streaming monitor", ["buffer-bytes"]),
    "stream-read": ("Read messages from the streaming monitor", []),
    "stream-stop": ("Stop the streaming monitor", []),
}


class Controller:
    """In-process API for use from a single thread."""

    def __init__(self, device=0, backend="native", library=None):
        if backend not in ("native", "demo"):
            raise ValueError("backend must be native or demo")
        self.device = bounded(number(device), 0, 39, "Device number")
        if backend == "native" and __import__("sys").platform == "win32":
            bounded(self.device, 0, 7, "Windows USB index")
        self.backend_name = backend
        self.backend = (DemoBackend if backend == "demo" else NativeBackend)(library)
        self.connected = False
        self.generator = SignalGenerator(self)

    def open(self):
        if not self.connected:
            self.backend.open(self.device)
            self.connected = True
            trace("Connection opened", device=self.device, backend=self.backend_name)
        return self

    def __enter__(self): return self.open()

    def __exit__(self, *_): self.close()

    def close(self):
        if self.connected:
            try:
                try:
                    self.generator.stop("connection-closed")
                finally:
                    self.backend.close()
            finally:
                self.connected = False
                trace("Connection closed", device=self.device)

    def execute(self, command, **params):
        if not self.connected:
            raise DeviceError("No open connection")
        trace("Command", command=command, params=params, backend=self.backend_name)
        try:
            if command in CATALOG:
                if self.generator.running:
                    raise DeviceError("Stop GL before issuing SDK commands or reading the SDK event queue")
                if self.backend.streaming:
                    raise DeviceError("Stop the streaming monitor before issuing other SDK commands")
                clean = validate(command, params, self.backend.platform)
                result = self.backend.execute(command, clean)
            else:
                result = self._operation(command, params)
            trace("Command result", command=command, result=result)
            return result
        except Exception:
            LOGGER.exception("Command failed", extra={"details": {"command": command, "params": params}})
            raise

    def _operation(self, command, params):
        params = {k.replace("_", "-"): v for k, v in params.items()}
        if command not in OPERATIONS:
            raise ValueError(f"Unknown command: {command}")
        extras = set(params) - set(OPERATIONS[command][1])
        if extras: raise ValueError(f"Unexpected parameters: {sorted(extras)}")
        if self.backend.streaming and command not in ("stream-read", "stream-stop"):
            raise DeviceError("Stop the streaming monitor first")
        if self.generator.running and command not in ("generator-status", "generator-stop"):
            raise DeviceError("Stop the GL generator first")
        if command == "generator-start": return self.generator.start(params)
        if command == "generator-status": return self.generator.status()
        if command == "generator-stop": return self.generator.stop()
        if command == "info":
            return {"device": self.device, "backend": self.backend_name,
                    "mode": self.execute("tmkgetmode"), "hardware_version": self.execute("tmkgethwver"),
                    "serial": self.execute("tmkreadsn")}
        if command == "event": return self.backend.event()
        if command == "stream-start":
            size = bounded(number(params.get("buffer-bytes", 1048576)), 4096, 64*1024*1024, "Buffer size in bytes")
            self.backend.stream_start(size)
            return {"streaming": True, "buffer_bytes": size}
        if command == "stream-read": return self.backend.stream_read()
        if command == "stream-stop":
            self.backend.stream_stop()
            return {"streaming": False}
        if command in ("bc-send", "bc-receive"):
            return self._exchange(command, params)
        if command == "rt-config":
            address = bounded(number(params["address"]), 0, 30, "Remote terminal address")
            subaddress = bounded(number(params["subaddress"]), 1, 30, "Data subaddress")
            direction = str(params.get("direction", "receive"))
            if direction not in ("receive", "transmit"):
                raise ValueError("direction must be receive or transmit")
            data = words(params.get("data", [0]), self.backend.platform)
            bounded(len(data), 1, 32, "Word count")
            # A repeated RT reset preserves the enable state (tmkguide, p. 31).
            if self.execute("tmkgetmode") == number("RT_MODE", self.backend.platform):
                self.execute("rtenable", enable="RT_DISABLE")
            self.execute("rtreset")
            # Clear hardware-bit mode for data subaddresses 1–30 because an RT reset preserves it.
            self.execute("rtdefmode", mode=0)
            self.execute("rtdefpage", page=0)
            sdk_direction = "RT_TRANSMIT" if direction == "transmit" else "RT_RECEIVE"
            self.execute("rtdefsubaddr", dir=sdk_direction, sub_addr=subaddress)
            self.execute("rtputblk", addr=0, data=data)
            # The address write enables the RT, so prepare its RAM first.
            self.execute("rtdefaddress", address=address)
            return {"address": address, "subaddress": subaddress, "direction": direction, "data": data,
                    "note": "The remote terminal remains active until the connection closes"}
        raise ValueError(command)

    def generator_sdk(self, command, params):
        """Validate and log each SDK call made by the generator."""
        clean = validate(command, params, self.backend.platform)
        trace("GL generator call", command=command, params=clean)
        result = self.backend.execute(command, clean)
        trace("GL generator SDK result", command=command, result=result)
        return result

    def poll(self):
        self.generator.tick()

    def poll_delay(self):
        return self.generator.delay()

    def _exchange(self, command, params):
        address = bounded(number(params["address"]), 0, 31 if command == "bc-send" else 30, "Remote terminal address")
        subaddr = bounded(number(params["subaddress"]), 1, 30, "Data subaddress")
        bus = str(params.get("bus", "A")).upper()
        if bus not in ("A", "B"):
            raise ValueError("bus must be A or B")
        timeout = bounded(number(params.get("timeout", 1000)), 1, 60000, "Timeout in milliseconds")
        receive = command == "bc-receive"
        data = [] if receive else words(params["data"], self.backend.platform)
        length = bounded(number(params["length"]) if receive else len(data), 1, 32, "Word count")
        self.execute("bcreset")
        self.execute("bcdefbase", base=0)
        self.execute("bcdefbus", bus=f"BUS_{bus}")
        # A zero in the lowest five bits of the command word means 32 words.
        cw = (address << 11) | (0x400 if receive else 0) | (subaddr << 5) | (length & 31)
        self.execute("bcputw", addr=0, data=cw)
        if data: self.execute("bcputblk", addr=1, data=data)
        control = "DATA_RT_BC" if receive else ("DATA_BC_RT_BRCST" if address == 31 else "DATA_BC_RT")
        # Drain stale events so they cannot be mistaken for the new exchange completing.
        for _ in range(1024):
            if self.backend.event()["interrupt"] == 0:
                break
        else:
            raise DeviceError("The event queue did not clear. The exchange did not start")
        bc_mode = number("BC_MODE", self.backend.platform)
        try:
            self.execute("bcstart", base=0, ctrl_code=control)
            deadline = time.monotonic() + timeout / 1000
            while True:
                event = self.backend.event()
                if event["interrupt"] in (1, 2) and event["mode"] == bc_mode:
                    break
                if time.monotonic() >= deadline:
                    raise DeviceError(f"No exchange completion event within {timeout} ms")
                time.sleep(0.002)
        except (Exception, KeyboardInterrupt):
            # bcstop controls chains started with bcstartx. Reset an uncertain single exchange.
            try:
                self.execute("bcreset")
            except Exception:
                LOGGER.exception("Could not reset the bus controller after an interrupted exchange")
            raise
        result = event["data"][0] & 0xFFFF
        if event["interrupt"] == 2 or result != 0:
            raise DeviceError(f"Exchange failed with status 0x{result:04X} and event {event}")
        read = self.execute("bcgetblk", addr=2, length=length) if receive else data
        status = None if address == 31 else self.execute("bcgetw", addr=1 if receive else length+1)
        return {"command_word": cw, "data": read, "status_word": status, "event": event, "bus": bus}


def list_devices(backend="native"):
    if backend == "demo": return [{"device": 0, "name": "TA1-USB DEMO", "available": True}]
    return discover()
