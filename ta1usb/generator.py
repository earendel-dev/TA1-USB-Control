"""Repeat bus controller buffer contents like SP and GL in the ELCUS test utility."""

import time
import re
from .logging_config import trace, LOGGER
from .model import DeviceError, bounded, number

# Default generator values and data word presets.
DEFAULT_COMMAND_WORD = 0x0AA0
DEFAULT_DATA_WORD = 0x8000
DATA_PATTERNS = (0x8000, 0x7FFF, 0x0000, 0xFFFF, 0x5555, 0xAAAA)


def hex_word(value, platform=None):
    """Parse hex strings like BF's data_H and use Python integers as-is."""
    if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]+", value.strip()):
        value = int(value.strip(), 16)
    return bounded(number(value, platform), 0, 65535, "16-bit hex word")


def configuration(params, platform):
    """Apply BF 0 0 and BF 1 32: command word at 0, data words at 1 through 32."""
    channel = bounded(number(params.get("channel", 1), platform), 1, 2, "Bus")
    first = hex_word(params.get("first-word", DEFAULT_COMMAND_WORD), platform)
    fill = hex_word(params.get("fill", DEFAULT_DATA_WORD), platform)
    data = params.get("data", [fill] * 32)
    if isinstance(data, str): data = [v for v in re.split(r"[,;\s]+", data.strip()) if v]
    if not isinstance(data, (tuple, list)):
        raise ValueError("Data must contain 32 hex words")
    data = [hex_word(v, platform) for v in data]
    if len(data) != 32:
        raise ValueError("The generator requires exactly 32 data words at addresses 1 through 32")
    control = params.get("control", "DATA_BC_RT")
    if isinstance(control, str) and re.fullmatch(r"[01]{1,4}", control.strip()):
        control = int(control, 2)
    control = number(control, platform)
    if control not in (0, 1, 2, 3, 4, 5, 8, 10, 11, 12):
        raise ValueError("Valid SC format codes are 0, 1, 2, 3, 4, 5, 8, 10, 11, and 12")
    return {"channel": channel, "first_word": first, "word0": first, "data": data,
            "buffer": [first, *data], "buffer_address": 0,
            "sp_us": bounded(number(params.get("sp", 10000), platform), 0, 27461, "SP (microseconds)"),
            "count": bounded(number(params.get("count", 0), platform), 0, 0xFFFFFFFF, "GL run count"),
            "control": control,
            "timeout_ms": bounded(number(params.get("timeout", 1000), platform), 1, 60000, "Event timeout (milliseconds)")}


class SignalGenerator:
    """Run a nonblocking loop and keep every SDK call on the controlling thread."""

    def __init__(self, controller, clock=time.perf_counter):
        self.controller, self.clock = controller, clock
        self.running = False
        self.config = None
        self.started = self.completed = self.exchange_errors = self.timeouts = 0
        self.last_event = self.last_error = None
        self.stop_reason = "not-started"
        self.waiting = False
        self.needs_event_drain = False
        self.next_start = self.deadline = self.began = self.ended = 0.0

    def sdk(self, command, **params):
        return self.controller.generator_sdk(command, params)

    def _prepare_buffer(self, config):
        self.sdk("bcreset")
        self.sdk("bcdefbase", base=0)
        self.sdk("bcdefbus", bus=config["channel"] - 1)
        # TMK.C implements BF as a block write, including a range of one word.
        self.sdk("bcputblk", addr=0, data=[config["first_word"]])
        self.sdk("bcputblk", addr=1, data=config["data"])

    def _drain_events(self):
        for _ in range(1024):
            if self.controller.backend.event()["interrupt"] == 0:
                return
        raise DeviceError("Could not clear the event queue before starting GL")

    def start(self, params):
        if self.running:
            raise DeviceError("Stop the running GL generator first")
        config = configuration(params, self.controller.backend.platform)
        self._prepare_buffer(config)
        self._drain_events()
        self.config = config
        self.started = self.completed = self.exchange_errors = self.timeouts = 0
        self.last_event = self.last_error = None
        self.began = self.next_start = self.clock()
        self.ended = 0.0
        self.stop_reason = None
        self.waiting = False
        self.needs_event_drain = False
        self.running = True
        trace("GL generator started", config=config)
        self.tick()
        if self.last_error:
            raise DeviceError(self.last_error)
        return self.status()

    def status(self):
        return {"running": self.running, "started": self.started, "completed": self.completed,
                "exchange_errors": self.exchange_errors, "timeouts": self.timeouts,
                "last_event": self.last_event, "last_error": self.last_error,
                "stop_reason": self.stop_reason,
                "elapsed": max(0.0, (self.clock() if self.running else self.ended) - self.began),
                "config": self.config}

    def stop(self, reason="requested"):
        if self.running:
            pending = self.waiting
            self.running = False
            self.waiting = False
            self.ended = self.clock()
            self.stop_reason = reason
            try:
                if pending:
                    # bcstop is for chains started with bcstartx.
                    self.sdk("bcreset")
            finally:
                trace("GL generator stopped", status=self.status())
        return self.status()

    def tick(self):
        if not self.running:
            return
        try:
            self._tick()
        except Exception as exc:
            self.last_error = str(exc)
            LOGGER.exception("SDK failure in the GL generator")
            try:
                self.stop("sdk-error")
            except Exception:
                LOGGER.exception("Failed to stop GL after an SDK error")

    def _tick(self):
        if self.waiting:
            event = self.controller.backend.event()
            if event["interrupt"]:
                trace("GL generator event", sdk_event=event)
                self.last_event = event
                if event["mode"] == 0 and event["interrupt"] in (1, 2):
                    self.completed += 1
                    if event["interrupt"] == 2 or event["data"][0] & 0xFFFF:
                        self.exchange_errors += 1
                    self.waiting = False
                    # Start the SP pause after the exchange completes.
                    self.next_start = self.clock() + self.config["sp_us"] / 1_000_000
            if self.waiting and self.clock() >= self.deadline:
                self.timeouts += 1
                trace("GL generator event timed out", started=self.started, timeout_ms=self.config["timeout_ms"])
                if self.config["count"] and self.started >= self.config["count"]:
                    self.stop("count-complete")
                    return
                # Quiesce the previous launch before retrying after a host timeout.
                self._prepare_buffer(self.config)
                self.waiting = False
                self.needs_event_drain = True
                self.next_start = self.clock() + self.config["sp_us"] / 1_000_000
            if self.waiting:
                return
            if self.config["count"] and self.started >= self.config["count"]:
                self.stop("count-complete")
                return
        if self.clock() >= self.next_start:
            if self.needs_event_drain:
                self._drain_events()
                self.needs_event_drain = False
            self.waiting = True
            self.sdk("bcstart", base=0, **{"ctrl-code": self.config["control"]})
            self.started += 1
            self.deadline = self.clock() + self.config["timeout_ms"] / 1000

    def delay(self):
        if not self.running:
            return 0.1
        if self.waiting:
            return 0.001
        return max(0.0, min(0.01, self.next_start - self.clock()))
