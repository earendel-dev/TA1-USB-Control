# Validation

Run the test suite from the checkout with the dependencies in `requirements.txt` installed.

```sh
python -m unittest discover -s tests -v
```

Use `QT_QPA_PLATFORM=offscreen` on a host without a display. Linux SDK tests require the Elcus headers, a C compiler, and the locally built `native/linux/libta1usb.so`. See the [hardware setup](../README.md#hardware-setup) for these optional test dependencies.

## Coverage

- CLI, persistent Python client, JSON Lines requests, malformed input, EOF, and diagnostic logs.
- Buffer limits, 32-word and broadcast exchanges, controller recovery after an uncertain start or completion, and remote terminal configuration before activation.
- Windows USB event layout, process registration, and resource cleanup using a simulated SDK boundary.
- Linux C ABI using the original `ltmk.h`, plus exported symbols in a locally built SDK shared library.
- USB event field order across the two SDKs, `rtenable` setter results, and the streaming monitor record layout and overflow flags. The Linux monitor reads one record per SDK call and returns a bounded batch to callers.
- SP/GL block writes and SC parsing, the ten standalone BC buffer layouts in `tmkguide.pdf`, finite counts, software delay after completion, response errors, timeouts, and session cleanup.
- Qt tabs, payload entry, resizing and scroll behavior, theme persistence, and interaction with the separate control process.

## SDK provenance and bench testing

The three checked-in SDK archives matched fresh downloads from Elcus byte for byte, as did the 37 tracked files extracted from them. The packaged Linux `libta1usb.so` matched a fresh build from the original `ltmk.c`. Export checks found all required symbols on Windows x86, Windows x64, and Linux x86-64.

The software checks use demo and mocked SDK calls. Bench verification covers the actual Manchester waveform, inter-message timing, USB packet bytes, and monitor capture losses on a connected TA1-USB.

The December 3, 2026 audit passed 47 tests on Windows x64 with two Linux-only checks skipped. All 49 tests passed on Ubuntu 24.04 / WSL 2.

## Previous vendor SDK audit

The November 25, 2026 audit recorded 30 passing tests on Ubuntu 24.04 / WSL 2, including the SDK ABI and WSLg GUI checks. Windows x64 recorded 28 passing tests and two Linux-specific skips. Both runs used Python 3.12, PyQt6 6.7.1, and Qt 6.7.3. See [the command audit](COMMAND_AUDIT.txt) for the interface details checked against the vendor headers.

The Linux ABI check measured 22 bytes for `TTmkConfigData` and 12 bytes for `TTmkEventData`, with event mode and payload offsets of 4 and 6 bytes. A locally built x86-64 shared library loaded successfully and exported the documented functions. The original build used GCC 13.3.0 and unchanged vendor source.

Both platforms were checked without a physical TA1-USB. The kernel module, physical bus exchanges, signal integrity, timing accuracy, and capture losses remain unverified.
