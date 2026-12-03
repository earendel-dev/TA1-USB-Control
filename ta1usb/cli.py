"""Accept named arguments and serve non-interactive JSON Lines requests."""

import argparse
import json
import sys
import time
import os
import queue
import threading
from . import __version__
from .logging_config import LOGGER, enable_file, disable_file, trace
from .model import CATALOG, CONSTANTS, DeviceError, ROOT, duration
from .service import Controller, OPERATIONS, list_devices
from .generator import DEFAULT_COMMAND_WORD, DEFAULT_DATA_WORD


def parser():
    p = argparse.ArgumentParser(description="Control TA1-USB through the CLI, PyQt6 GUI, or JSON Lines",
                                epilog="Example: python -m ta1usb --backend demo generate --channel 1 --first-word 0x083F --fill 0xAAAA --sp 10000 --count 10")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--device", "-d", default=0, type=int, help="Device index (physical USB index 0 to 7 on Windows)")
    p.add_argument("--backend", choices=["native", "demo"], default="native", help="Use the native SDK or the demo simulator")
    p.add_argument("--library", help="Path to the Windows SDK DLL or libta1usb.so")
    p.add_argument("--log", action="store_true", help="Write a full log beside main.py")
    p.add_argument("--log-file", help="Write a full log to the given path")
    p.add_argument("--json", action="store_true", help="Print the result as JSON")
    p.add_argument("--hold", type=duration, default=0, metavar="SECONDS", help="Keep the connection open after the command completes")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND", title="Commands")
    gen = sub.add_parser("generate", aliases=["GL", "gl"], help="Run the SP/GL Manchester generator")
    gen.add_argument("--channel", type=int, choices=[1, 2], default=1, help="1 for bus A, 2 for bus B")
    gen.add_argument("--first-word", "--command-word", dest="first_word", default=f"0x{DEFAULT_COMMAND_WORD:04X}", help="Hex command word at address 0 (default 0x0AA0, equivalent to BF 0 0)")
    gen.add_argument("--fill", default=f"0x{DEFAULT_DATA_WORD:04X}", help="Fill all 32 data words with this value (default 0x8000)")
    gen.add_argument("--data", nargs="+", help="Supply exactly 32 separate data words at addresses 1 through 32 instead of --fill")
    gen.add_argument("--sp", type=int, default=10000, help="Post-message pause in microseconds (0 to 27461)")
    gen.add_argument("--count", type=int, default=0, help="Number of GL runs (0 runs until Ctrl+C)")
    gen.add_argument("--control", default="DATA_BC_RT",
                     help="SC code in 1 to 4 binary digits (e.g. 10 or 1000), hex with 0x, or an SDK constant (default DATA_BC_RT)")
    gen.add_argument("--timeout", type=int, default=1000, help="Completion event timeout in milliseconds")
    sub.add_parser("gui", help="Open the PyQt6 interface")
    sub.add_parser("devices", help="Find TA1-USB adapters without changing their mode")
    sub.add_parser("commands", help="List commands and their parameters")
    sub.add_parser("constants", help="List constants from the vendor SDK")
    sub.add_parser("doctor", help="Check the environment, SDK libraries, and devices")
    sub.add_parser("session", help="Serve commands from another program over JSON Lines")
    b = sub.add_parser("batch", help="Run a JSON array of commands over one connection")
    b.add_argument("file", help="JSON file containing an array of {command, params} objects")
    capture = sub.add_parser("capture", help="Stream monitor messages as JSON Lines")
    capture.add_argument("--seconds", type=duration, default=10)
    capture.add_argument("--count", type=int, default=0, help="Stop after N messages (0 applies only the time limit)")
    capture.add_argument("--buffer-bytes", type=int, default=1048576)
    for name, spec in CATALOG.items():
        cmd = sub.add_parser(name, help=spec["description"], description=spec["description"])
        for param in spec["params"]:
            cmd.add_argument("--" + param["name"], required=True,
                             help="Words separated by spaces or commas" if param["type"] == "words" else "Decimal, 0x-prefixed hex, or SDK constant",
                             **({"nargs": "*"} if param["type"] == "words" else {}))
    for name, (desc, params) in OPERATIONS.items():
        cmd = sub.add_parser(name, help=desc, description=desc)
        for param in params:
            required = param in ("address", "subaddress", "length") or (name == "bc-send" and param == "data")
            cmd.add_argument("--"+param, required=required, **({"nargs": "+"} if param == "data" else {}))
    return p


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def failure(exc, request_id=None):
    return {"id": request_id, "ok": False, "error": {"type": type(exc).__name__, "message": str(exc)}}


def serve(args):
    controller = Controller(args.device, args.backend, args.library)
    try:
        controller.open()
        emit({"event": "ready", "ok": True, "protocol": 1, "backend": args.backend, "device": args.device})
        requests = queue.Queue(maxsize=128)

        def read_requests():
            # Only input runs on a separate thread. The main thread owns the SDK and GL.
            # os.read avoids holding the TextIOWrapper lock during shutdown.
            buffer = b""
            try:
                while True:
                    chunk = os.read(sys.stdin.fileno(), 65536)
                    if not chunk:
                        if buffer: requests.put(buffer)
                        break
                    buffer += chunk
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        requests.put(line)
                    if len(buffer) > 1024*1024:
                        requests.put(ValueError("Request line exceeds 1 MiB"))
                        break
            except Exception as exc:
                requests.put(exc)
            finally:
                requests.put(None)

        threading.Thread(target=read_requests, name="JSON-input", daemon=True).start()
        while True:
            controller.poll()
            try:
                if controller.generator.running:
                    line = requests.get_nowait()
                else:
                    line = requests.get(timeout=0.1)
            except queue.Empty:
                if controller.generator.running:
                    # sleep uses a high-resolution timer on Windows. Queue timeouts
                    # can round up to the system clock tick.
                    time.sleep(min(0.001, controller.poll_delay()))
                continue
            if line is None: break
            if isinstance(line, Exception):
                emit(failure(line))
                break
            if len(line) > 1024*1024:
                emit(failure(ValueError("Request line exceeds 1 MiB")))
                break
            request_id = None
            try:
                request = json.loads(line.decode("utf-8"))
                if not isinstance(request, dict): raise ValueError("Request must be a JSON object")
                request_id = request.get("id")
                command = request["command"]
                params = request.get("params", {})
                if not isinstance(command, str) or not isinstance(params, dict):
                    raise ValueError("command must be a string and params must be an object")
                if command == "close":
                    controller.close()
                    emit({"id": request_id, "ok": True, "result": {"closed": True}})
                    break
                if command == "commands":
                    result = {"sdk": CATALOG, "operations": OPERATIONS}
                elif command == "devices": result = list_devices(args.backend)
                elif command == "logging":
                    if type(params.get("enabled")) is not bool:
                        raise ValueError("logging.enabled must be true or false")
                    path = enable_file(params.get("file")) if params["enabled"] else disable_file()
                    result = {"log_file": str(path) if path else None}
                else: result = controller.execute(command, **params)
                emit({"id": request_id, "ok": True, "result": result})
            except (Exception,) as exc:
                LOGGER.exception("JSON Lines request failed")
                emit(failure(exc, request_id))
        return 0
    except Exception as exc:
        LOGGER.exception("Could not open the session")
        emit(failure(exc))
        return 2
    finally:
        controller.close()


def doctor(args):
    from pathlib import Path
    import ctypes
    platform = "windows" if sys.platform == "win32" else "linux"
    folder = ROOT / f"vendor/sdk/ta1-usb_disk/Windows/INCLUDE/dll{ctypes.sizeof(ctypes.c_void_p)*8}"
    files = [folder / "USB_TA_DRV.dll", folder / "USB_TA_VC2.dll"] if platform == "windows" else [ROOT / "native/linux/libta1usb.so"]
    return {"python": sys.version, "executable": sys.executable, "platform": sys.platform,
            "pointer_bits": ctypes.sizeof(ctypes.c_void_p)*8, "root": str(ROOT),
            "libraries": [{"path": str(p), "exists": p.is_file()} for p in files],
            "devices": list_devices(args.backend),
            "note": "File and device checks do not verify exchanges on the physical bus"}


def main(argv=None):
    # Use UTF-8 on every platform, including when connected to a Windows pipe.
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"): stream.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    if args.command != "gui" and (args.log or args.log_file):
        enable_file(args.log_file)
    trace("Application started", argv=argv if argv is not None else sys.argv[1:], version=__version__)
    try:
        if args.command == "gui":
            from .gui import run
            return run(args)
        if args.command == "session": return serve(args)
        if args.command == "devices": result = list_devices(args.backend)
        elif args.command == "doctor": result = doctor(args)
        elif args.command == "commands": result = {"sdk": CATALOG, "operations": OPERATIONS}
        elif args.command == "constants": result = CONSTANTS["windows" if sys.platform == "win32" else "linux"]
        else:
            with Controller(args.device, args.backend, args.library) as controller:
                if args.command == "batch":
                    from pathlib import Path
                    requests = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
                    if not isinstance(requests, list): raise ValueError("Batch file must contain a JSON array")
                    result = []
                    for request in requests:
                        result.append({"command": request["command"], "result": controller.execute(request["command"], **request.get("params", {}))})
                elif args.command in ("generate", "GL", "gl"):
                    params = {"channel": args.channel, "first-word": args.first_word,
                              "fill": args.fill, "sp": args.sp, "count": args.count,
                              "control": args.control, "timeout": args.timeout}
                    if args.data is not None: params["data"] = " ".join(args.data)
                    controller.execute("generator-start", **params)
                    if not args.json:
                        print(f"GL started on channel {args.channel} with SP {args.sp} µs. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
                    while controller.generator.running:
                        controller.poll()
                        time.sleep(controller.poll_delay())
                    result = controller.execute("generator-status")
                    if result["last_error"]:
                        raise DeviceError(result["last_error"])
                elif args.command == "capture":
                    if args.count < 0: raise ValueError("count must be nonnegative")
                    controller.execute("stream-start", buffer_bytes=args.buffer_bytes)
                    start, count = time.monotonic(), 0
                    try:
                        while time.monotonic() - start < args.seconds and (args.count == 0 or count < args.count):
                            item = controller.execute("stream-read")
                            if item["overflow_device"] or item["overflow_driver"]:
                                emit({"event": "overflow", **item})
                            for message in item["messages"]:
                                emit({"event": "message", **message})
                                count += 1
                                if args.count and count >= args.count:
                                    break
                            if not item["messages"] or args.backend == "demo": time.sleep(0.02)
                    finally:
                        controller.execute("stream-stop")
                    result = {"messages": count, "elapsed": time.monotonic()-start}
                else:
                    fields = [p["name"] for p in CATALOG[args.command]["params"]] if args.command in CATALOG else OPERATIONS[args.command][1]
                    params = {name: getattr(args, name.replace("-", "_")) for name in fields if getattr(args, name.replace("-", "_")) is not None}
                    # argparse collects each token separately. Commas are also accepted.
                    for key in ("data",):
                        if isinstance(params.get(key), list): params[key] = " ".join(params[key])
                    result = controller.execute(args.command, **params)
                if args.hold: time.sleep(args.hold)
        if args.json or args.command == "capture": emit({"ok": True, "result": result})
        else: print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print("Stopped", file=sys.stderr)
        return 130
    except Exception as exc:
        LOGGER.exception("Application error")
        if args.json: emit(failure(exc))
        else: print(f"Error: {exc}", file=sys.stderr)
        return 2
    finally:
        disable_file()
