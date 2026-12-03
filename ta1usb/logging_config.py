"""Write a full JSON Lines log beside the application when requested."""

import datetime as dt
import json
import logging
from pathlib import Path
from .model import ROOT

LOGGER = logging.getLogger("ta1usb")
LOGGER.addHandler(logging.NullHandler())
LOGGER.setLevel(logging.DEBUG)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {"time": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
                "level": record.levelname, "pid": record.process, "thread": record.threadName,
                "event": record.getMessage(), "details": getattr(record, "details", {})}
        if record.exc_info:
            data["traceback"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)


def enable_file(path=None):
    disable_file()
    target = Path(path).resolve() if path else ROOT / ("ta1usb-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
    handler = logging.FileHandler(target, encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    LOGGER.addHandler(handler)
    LOGGER.info("File logging enabled", extra={"details": {"file": str(target)}})
    return target


def disable_file():
    for handler in list(LOGGER.handlers):
        if isinstance(handler, logging.FileHandler):
            LOGGER.removeHandler(handler)
            handler.close()


def trace(event, **details):
    LOGGER.debug(event, extra={"details": details})
