# TA1-USB Control

Python CLI, PyQt6 desktop application, and JSON Lines API for the Elcus TA1-USB adapter. The application supports SP/GL generation, single bus-controller exchanges, remote-terminal configuration, and bus monitoring.

## Portable releases

Download the Windows x64 or Linux x86-64 archive from [GitHub Releases](https://github.com/earendel-dev/TA1-USB-Control/releases) and extract the entire archive. Each bundle contains Python 3.12, PyQt6, and the SDK files for its platform.

- **Windows.** Run `.\ta1.cmd --backend demo gui` in PowerShell.
- **Linux.** Run `sh ta1.sh --backend demo gui` from the extracted directory. Qt requires glibc 2.28 or later and the system libraries for the chosen display backend.

Demo mode uses a simulated adapter. For native operation, install the OS driver as described in [Hardware setup](#hardware-setup).

## Run from source

Use Python 3.12 on Windows or Linux x86-64.

Run these commands in PowerShell from the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ta1usb --backend demo gui
```

On Linux, run these commands from the repository root.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m ta1usb --backend demo gui
```

The command-line demo can run with Python alone. When running from source, activate your virtual environment to use the `python` commands below. In a portable release, replace `python -m ta1usb` with `.\ta1.cmd` on Windows or `sh ta1.sh` on Linux. The wrappers use the portable interpreter when present and Python on PATH otherwise.

## SP / GL generator

In the **Generator** tab, select channel 1 (bus A) or 2 (bus B), set the command word at address 0, fill or edit the 32 data words, set SP, and press **GL**. **Stop generator** ends the loop. The app opens with the preset `0x0AA0`, `0x8000`, and SP 10,000 µs. The Elcus utility starts with SP 0. The fill presets are `0x8000`, `0x7FFF`, `0x0000`, `0xFFFF`, `0x5555`, and `0xAAAA`.

The following demo runs 100 exchanges with the buffer profile `BF 0 0 0820`, `BF 1 32 AAAA`, `SP 10000`, `GL`.

```sh
python -m ta1usb --backend demo --json GL --channel 1 --command-word 0820 --fill AAAA --sp 10000 --count 100
```

The generator uses base 0 and control code `SC 0000` (`DATA_BC_RT`) by default. It writes address 0 and addresses 1–32 with separate SDK block writes, as in the Elcus utility. The command word and control code determine the transmitted word count and format. The adapter forms the Manchester signal, synchronization, and parity. Demo mode simulates the RAM layout and completion of standalone BC exchanges. The native backend supports SDK chain operations such as `bcstartx`.

`generate`, `GL`, and `gl` are aliases. Generator words are hexadecimal, including unprefixed values such as `0820`. `--first-word` is an alias for `--command-word`. Use `--data` with exactly 32 words for individual values. `--control` accepts one to four binary digits as in the Elcus `SC` command. For example, `10` means `DATA_RT_RT` and `1010` means `DATA_RT_RT_BRCST`. SDK names and explicit hexadecimal values such as `0xA` are also accepted. `--count 0` repeats until Ctrl+C. SP ranges from 0 to 27,461 µs and starts after the host observes completion. Timing depends on the host and USB. Exceptional completions are counted and generation continues. The host resets and restores BC settings before retrying after a completion timeout. An SDK call failure stops generation and appears in `last_error`.

## Hardware setup

The repository contains the original Elcus archives in `vendor/archives/` and the extracted SDKs in `vendor/sdk/`. The portable bundles include the files for their respective platforms. Install the operating system driver before using the adapter. See [upstream downloads and checksums](docs/SOURCES.md).

**Windows x64.** Install the signed driver from `vendor/sdk/ta1usb_w10sign/drv64/sign2021w10all/` through Device Manager. The application calls `USB_TA_DRV.dll` with its companion `USB_TA_VC2.dll` from `vendor/sdk/ta1-usb_disk/Windows/INCLUDE/dll64/`. `--device` selects the physical index `EZUSB-0` through `EZUSB-7`.

The desktop language selector offers English and Russian. On Windows the desktop application warns when it can identify a different driver bound to the TA1-USB. The warning leaves the connection controls available.

**Linux x86-64.** The prebuilt userspace library is `native/linux/libta1usb.so`. To rebuild it for your system, run `sh scripts/build_linux_sdk.sh` with a C compiler installed. Follow `vendor/sdk/ta1usblin0109m/readme_usb0109m_utf.txt` to build and install the separate kernel driver for the target kernel. Give the application user access to the resulting `/dev/tmk1553busbN` device. If the SDK sees other Elcus boards, its device index can differ from the node suffix.

Run these checks after setup.

```sh
python -m ta1usb doctor
python -m ta1usb devices
python -m ta1usb --device 0 --log info
```

Use `--library PATH` to select an SDK library explicitly. On Windows, point it to `USB_TA_DRV.dll` and place `USB_TA_VC2.dll` in the same directory. The native backend is the default. Run `python -m ta1usb --backend demo gui` to launch the simulator explicitly.

## CLI and Python API

Put global options before the subcommand and operation-specific arguments after it.

```sh
python -m ta1usb --backend demo --json bc-send --address 5 --subaddress 1 --data 0x1234 0xABCD
python -m ta1usb --backend demo batch examples/rt_session.json
python -m ta1usb --backend demo capture --seconds 2 --count 3
python -m ta1usb bcstart --help
```

General SDK arguments accept decimal numbers, hexadecimal with a `0x` prefix, and named SDK constants. Use `|` to combine constants. `bc-send` and `bc-receive` accept 1–32 words on data subaddresses 1–30. Address 31 is reserved for broadcast sends. Low-level SDK commands can configure other modes and chains. See the [command reference](docs/COMMANDS.md).

Use `Client` to keep one adapter connection open across commands. Run the example from the checkout, or install the checkout in your environment with `python -m pip install -e .` for use from another directory.

```python
from ta1usb import Client

with Client(device=0, backend="demo") as adapter:
    adapter.execute("generator-start", channel=1, first_word="0820", fill="AAAA", sp=10000)
    print(adapter.execute("generator-status"))
    adapter.execute("generator-stop")
```

Each client owns one control process. The generator continues between requests and stops at disconnect. A program using the in-process `Controller` directly must call `poll()` while the generator runs. See [Python examples](examples/).

For other languages, start `python -m ta1usb --backend demo session` and exchange UTF-8 JSON Lines over stdin and stdout. The first response has `"event":"ready"` and `"protocol":1`. Requests carry `id`, `command`, and, optionally, `params`.

```json
{"id":1,"command":"rtgetaddress"}
```

Each reply carries the same ID, an `ok` flag, and a `result` or `error` object. Requests are limited to 1 MiB. Sending `close` or closing stdin frees the adapter.

`--log` enables the UTF-8 JSON Lines diagnostic log. Use `--log-file PATH` to choose its location. The GUI can toggle logging during a session. The monitor keeps the raw words, decoded timer and status, and explicit overflow flags.

## Testing and offline dependencies

With the GUI dependencies installed, run `python -m unittest discover -s tests -v`. Use `QT_QPA_PLATFORM=offscreen` when running GUI tests without a display. The [validation notes](docs/VALIDATION.md) describe the SDK and simulator coverage.

For offline installation in a normal environment, use `python -m pip download --only-binary=:all: -r requirements.txt -d wheelhouse/PLATFORM` on a connected machine with the same platform and Python version, then `python -m pip install --no-index --find-links wheelhouse/PLATFORM -r requirements.txt` on the offline host. Use `windows-x86_64` or `linux-x86_64` for `PLATFORM`.

For a portable Python environment, download the archives listed in the [runtime sources](docs/SOURCES.md#python-and-gui-dependencies).

- **Windows.** Extract the embedded Python ZIP into `runtime/windows/`. In `runtime/windows/python312._pth`, add `..\..` and `Lib\site-packages` on separate lines. These entries let Python find the source and the local GUI packages.
- **Linux.** Extract the install-only archive into `runtime/linux/`, preserving its executable permissions and symlinks. The resulting executable is `runtime/linux/python/bin/python3`.

With the interpreter and three platform wheels in place, run `python scripts/restore_dependencies.py --platform windows` or `--platform linux` to populate the portable environment. See the [third-party notices](THIRD_PARTY_NOTICES.md).
