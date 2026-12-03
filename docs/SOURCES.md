# Sources

The SDK interface and SP/GL generator were checked against the Elcus documents and SDK archives below.

| Material | Contents |
| --- | --- |
| [TA1-USB product page](https://www.elcus.ru/boards.php?ID=ta1-usb) | Downloads, device description, and update notes |
| [SDK disk 1.9.2](https://www.elcus.ru/files/mil-std/ta1-usb_disk.zip) | Windows x86/x64 DLLs, headers, examples, and manuals |
| [Signed Windows driver](https://www.elcus.ru/files/mil-std/drv/ta1usb_w10sign.zip) | Signed x86 and x64 driver packages |
| [Linux SDK 1.9m](https://www.elcus.ru/files/mil-std/drv/ta1usblin0109m.zip) | `ltmk.c`, `ltmk.h`, and kernel driver sources |
| [TA1-USB technical reference](https://www.elcus.ru/files/mil-std/ta1_usb.pdf) | Adapter operation and connection |
| [TA device programming model](https://www.elcus.ru/files/mil-std/TA%20device%20program%20model.pdf) | Registers and operating modes |

[SHA-256 checksums](SHA256SUMS.json) identify the upstream archives and other third-party files used for the local validation bundle. Check downloaded archives before extraction if you need to reproduce that bundle.

On the SDK disk, `DOC/tmkref.pdf` lists commands, `DOC/tmkguide.pdf` covers operational sequences and exchange formats, and `DOC/MT_Func.pdf` documents the streaming monitor. See [the command audit](COMMAND_AUDIT.txt) for the relevant sections and implementation limits.

The native backend passes 16-bit words and control codes to the Elcus SDK. On Windows, the Elcus DLLs and kernel driver handle USB transfers. On Linux, `ltmk.c` forwards requests to the Elcus kernel driver, whose `tmk1553usb.c` and `tmknllusb.c` implement the transport. The adapter forms the electrical bus signal, synchronization, and parity.

## SDK bindings

The Windows catalog uses the USB `__cdecl` typedefs and `mt*` aliases from `Windows/INCLUDE/WDMTMKv2.h`. The Windows device setup and USB event structure follow `WDMTMKv2.cpp`. The Linux signatures follow `include/ltmk.h` from the Linux SDK update. Python allocates the arrays used for block commands and checks their lengths before calling C. The streaming SDK's internal buffer is measured in bytes, while each read buffer is measured in 16-bit words.

The SP/GL profile follows `DOC/TMK.TXT` and the functions `buf_fill()`, `set_ctrl_code()`, `set_pause()`, `start_loop_n()` and `start()` in `Windows/SOURCE/tmk/TMK.C`. The application uses `bcputblk` for both the one-word block at address 0 and the 32-word block at address 1. It uses the SDK header's `DATA_RT_RT_BRCST` value of `1010` (binary). `DOC/TMK.TXT` repeats `0010` on that line. The pause and repeat loop were also checked against `Linux/source/tmk/tmk.cpp`.

The Elcus utility starts with SP 0. The app preset sets SP to 10,000 µs and uses the microseconds specified in `DOC/TMK.TXT`. A finite GL run launches the requested number of exchanges. The app's Stop action prevents a further launch. The Elcus utility can issue a final `start_1()` when exiting its indefinite loop. The app uses `bcreset` when a standalone exchange is still outstanding and restores the buffer before retrying after a host timeout. The demo uses the base RAM layouts from `DOC/tmkguide.pdf`, page 38, figure 1.

## Python and GUI dependencies

The optional portable Windows environment uses [CPython 3.12.10 embedded x64](https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip). The optional portable Linux environment uses the x86-64, glibc, install-only stripped CPython 3.12.16 build from [python-build-standalone release 20261124](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124).

The GUI package versions can be installed from the project's requirements. Their upstream records are [PyQt6 6.7.1](https://pypi.org/pypi/PyQt6/6.7.1/json), [PyQt6-Qt6 6.7.3](https://pypi.org/pypi/PyQt6-Qt6/6.7.3/json), and [PyQt6-sip 13.8.0](https://pypi.org/pypi/PyQt6-sip/13.8.0/json).
