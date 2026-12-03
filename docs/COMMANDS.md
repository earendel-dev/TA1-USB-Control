# TA1-USB SDK commands

Run the examples after `python -m ta1usb`, `ta1.cmd` on Windows, or `sh ta1.sh` on Linux. Put global options before the command. Standard numeric arguments accept decimal, `0xHEX`, and SDK constants combined with `|`.

On Linux, the vendor's `ltmk.c` exposes `tmkgetevtime`, `tmkswtimer`, and `tmkgetswtimer` for the broader SDK. These operations are unsupported on a TA1-USB. `tmkgettimerl` returns 16 bits on Linux and 32 bits through the Windows USB DLL.

Block operations accept zero-length blocks. For an empty CLI write, pass `--data` without values. Data and flag subaddresses range from 1 to 30. Reversed flag ranges return an empty read or make no changes on write. In hardware-bit mode, available subaddresses also depend on `rtdefmode`. The `rt-config` command disables hardware-bit mode for ordinary subaddresses.

| Command | CLI arguments | Purpose | Platform |
| --- | --- | --- | --- |
| `bcdefbase` | `--base VALUE` | Select the BC memory base | Windows, Linux |
| `bcdefbus` | `--bus VALUE` | Select bus A or B | Windows, Linux |
| `bcdefirqmode` | `--irq-mode VALUE` | Set the BC interrupt mode | Windows, Linux |
| `bcdeflink` | `--base VALUE --ctrl-code VALUE` | Set the next base in a message chain | Windows, Linux |
| `bcgetansw` | `--ctrl-code VALUE` | Read the BC answer words for the control code | Windows, Linux |
| `bcgetbase` | — | Read the selected BC memory base | Windows, Linux |
| `bcgetblk` | `--addr VALUE --length VALUE` | Read a block from BC memory | Windows, Linux |
| `bcgetbus` | — | Read the selected bus | Windows, Linux |
| `bcgetirqmode` | — | Read the BC interrupt mode | Windows, Linux |
| `bcgetlink` | — | Read the current BC chain link | Windows, Linux |
| `bcgetmaxbase` | — | Read the highest BC memory base | Windows, Linux |
| `bcgetmsgtime` | — | Read the BC message timestamp | Windows, Linux |
| `bcgetstate` | — | Read the BC state | Windows, Linux |
| `bcgetw` | `--addr VALUE` | Read a word from BC memory | Windows, Linux |
| `bcputblk` | `--addr VALUE --data VALUE` | Write a block to BC memory | Windows, Linux |
| `bcputw` | `--addr VALUE --data VALUE` | Write a word to BC memory | Windows, Linux |
| `bcreset` | — | Switch the adapter to bus-controller mode | Windows, Linux |
| `bcstart` | `--base VALUE --ctrl-code VALUE` | Start a single exchange from the selected base | Windows, Linux |
| `bcstartx` | `--base VALUE --ctrl-code VALUE` | Start a message or message chain | Windows, Linux |
| `bcstop` | — | Stop the BC message chain | Windows, Linux |
| `mtdefbase` | `--base VALUE` | Select the monitor memory base | Windows, Linux |
| `mtdefirqmode` | `--irq-mode VALUE` | Set the monitor interrupt mode | Windows, Linux |
| `mtdeflink` | `--base VALUE --ctrl-code VALUE` | Set the next monitor base in the chain | Windows, Linux |
| `mtgetbase` | — | Read the selected monitor memory base | Windows, Linux |
| `mtgetblk` | `--addr VALUE --length VALUE` | Read a block from monitor memory | Windows, Linux |
| `mtgetirqmode` | — | Read the monitor interrupt mode | Windows, Linux |
| `mtgetlink` | — | Read the current monitor chain link | Windows, Linux |
| `mtgetmaxbase` | — | Read the highest monitor memory base | Windows, Linux |
| `mtgetmsgtime` | — | Read the monitor message timestamp | Windows, Linux |
| `mtgetstate` | — | Read the monitor state | Windows, Linux |
| `mtgetsw` | — | Read the monitor status word | Windows, Linux |
| `mtgetw` | `--addr VALUE` | Read a word from monitor memory | Windows, Linux |
| `mtputblk` | `--addr VALUE --data VALUE` | Write a block to monitor memory | Windows, Linux |
| `mtputw` | `--addr VALUE --data VALUE` | Write a word to monitor memory | Windows, Linux |
| `mtreset` | — | Switch the adapter to monitor mode | Windows, Linux |
| `mtstartx` | `--base VALUE --ctrl-code VALUE` | Start the monitor for a message or chain | Windows, Linux |
| `mtstop` | — | Stop the monitor chain | Windows, Linux |
| `rtbusy` | — | Check the RT busy state | Windows, Linux |
| `rtclranswbits` | `--clr-control VALUE` | Clear selected RT response bits | Windows, Linux |
| `rtclrflag` | — | Clear the flag for the selected RT subaddress | Windows, Linux |
| `rtdefaddress` | `--address VALUE` | Set the RT address (0–30) | Windows, Linux |
| `rtdefirqmode` | `--irq-mode VALUE` | Set the RT interrupt mode | Windows, Linux |
| `rtdefmode` | `--mode VALUE` | Set the RT mode | Windows, Linux |
| `rtdefpage` | `--page VALUE` | Select the RT memory page | Windows, Linux |
| `rtdefpagebus` | `--page VALUE` | Select the RT bus memory page | Windows, Linux |
| `rtdefpagepc` | `--page VALUE` | Select the RT host memory page | Windows, Linux |
| `rtdefsubaddr` | `--dir VALUE --sub-addr VALUE` | Select the RT direction and subaddress | Windows, Linux |
| `rtenable` | `--enable VALUE` | Enable or disable the RT, or query its state | Windows, Linux |
| `rtgap` | `--gap VALUE` | Set the RT delay, or read it with GET_RT_GAP | Windows |
| `rtgetaddress` | — | Read the RT address | Windows, Linux |
| `rtgetanswbits` | — | Read the RT response bits | Windows, Linux |
| `rtgetblk` | `--addr VALUE --length VALUE` | Read a block from RT memory | Windows, Linux |
| `rtgetcmddata` | `--bus-command VALUE` | Read the data word for a mode command | Windows, Linux |
| `rtgetflag` | `--dir VALUE --sub-addr VALUE` | Read the flag for the selected RT direction and subaddress | Windows, Linux |
| `rtgetflags` | `--dir VALUE --flag-min VALUE --flag-max VALUE` | Read a range of RT subaddress flags | Windows, Linux |
| `rtgetirqmode` | — | Read the RT interrupt mode | Windows, Linux |
| `rtgetmaxpage` | — | Read the highest RT memory page | Windows, Linux |
| `rtgetmode` | — | Read the RT mode | Windows, Linux |
| `rtgetmsgtime` | — | Read the RT message timestamp | Windows, Linux |
| `rtgetpage` | — | Read the selected RT memory page | Windows, Linux |
| `rtgetpagebus` | — | Read the selected RT bus memory page | Windows, Linux |
| `rtgetpagepc` | — | Read the selected RT host memory page | Windows, Linux |
| `rtgetstate` | — | Read the RT state | Windows, Linux |
| `rtgetsubaddr` | — | Read the selected RT direction and subaddress | Windows, Linux |
| `rtgetw` | `--addr VALUE` | Read a word from RT memory | Windows, Linux |
| `rtlock` | `--dir VALUE --sub-addr VALUE` | Lock the selected RT direction and subaddress | Windows, Linux |
| `rtputblk` | `--addr VALUE --data VALUE` | Write a block to RT memory | Windows, Linux |
| `rtputcmddata` | `--bus-command VALUE --data VALUE` | Write the data word for a mode command | Windows, Linux |
| `rtputflag` | `--dir VALUE --sub-addr VALUE --flag VALUE` | Write one RT subaddress flag | Windows |
| `rtputflags` | `--dir VALUE --flag-min VALUE --flag-max VALUE --data VALUE` | Write a range of RT subaddress flags | Windows, Linux |
| `rtputw` | `--addr VALUE --data VALUE` | Write a word to RT memory | Windows, Linux |
| `rtreset` | — | Switch the adapter to remote-terminal mode | Windows, Linux |
| `rtsetanswbits` | `--set-control VALUE` | Set selected RT response bits | Windows, Linux |
| `rtsetflag` | — | Set the flag for the selected RT subaddress | Windows, Linux |
| `rtunlock` | — | Unlock the RT | Windows, Linux |
| `tmkclrcwbits` | `--clr-control VALUE` | Clear selected control-word bits | Windows, Linux |
| `tmkdefdac` | `--value VALUE` | Set the DAC configuration | Windows |
| `tmkgetcwbits` | — | Read the control-word bits | Windows, Linux |
| `tmkgetdac` | — | Read the DAC value and mode | Windows |
| `tmkgetevtime` | — | Read the event timestamp | Windows (Linux USB unsupported) |
| `tmkgethwver` | — | Read the hardware version | Windows, Linux |
| `tmkgetmode` | — | Read the adapter operating mode | Windows, Linux |
| `tmkgetswtimer` | — | Read the software timer | Windows (Linux USB unsupported) |
| `tmkgettimer` | — | Read the hardware timer | Windows, Linux |
| `tmkgettimerl` | — | Read the long hardware timer value | Windows, Linux |
| `tmkreadsn` | — | Read the TA1-USB serial number | Windows, Linux |
| `tmksetcwbits` | `--set-control VALUE` | Set selected control-word bits | Windows, Linux |
| `tmkswtimer` | `--timer-ctrl VALUE` | Configure the software timer | Windows (Linux USB unsupported) |
| `tmktimeout` | `--time-out VALUE` | Set the response-word timeout | Windows, Linux |
| `tmktimer` | `--timer-ctrl VALUE` | Configure the hardware timer | Windows, Linux |

## SP / GL generator

`generate --channel 1|2 --command-word HEX --fill HEX --sp 10000 [--count N]` and its alias `GL` implement the vendor `BF 0 0`, `BF 1 32`, `SP`, `GL` sequence. The command word goes to address 0 and the 32 data words go to addresses 1–32. Base 0 and control code `0000` are the defaults. Use `--data` with exactly 32 hexadecimal words for individual values.

SP is 0–27,461 µs after exchange completion. A count of 0 repeats until Ctrl+C.

In a persistent session, use `generator-start`, `generator-status`, and `generator-stop`. Start parameters are `channel`, `first-word`, `fill` or `data`, `sp`, and `count`. For advanced use, override `control` or `timeout`. The `control` field accepts one to four binary digits as a string, an SDK constant name, or a numeric value. For example, `"10"` is `DATA_RT_RT` (2) and `"1010"` is `DATA_RT_RT_BRCST` (10).

## High-level operations

- `bc-send --address N --subaddress N --data WORD ... [--bus A|B] [--timeout MS]` sends one exchange from the bus controller to a remote terminal. Address 31 selects the broadcast format, which has no response word.
- `bc-receive --address N --subaddress N --length N [--bus A|B] [--timeout MS]` reads one exchange from a remote terminal. Both single-exchange commands wait for the SDK completion event and reset the controller when the SDK call fails to start the exchange or the completion cannot be confirmed.
- `rt-config --address N --subaddress N [--direction receive|transmit] [--data WORD ...]` prepares page 0 before setting the address that enables the remote terminal. The incoming command word sets the number of words transferred on the bus.
- `stream-start [--buffer-bytes N]`, `stream-read`, and `stream-stop` operate the streaming monitor in a persistent session. The CLI equivalent is `capture --seconds N [--count N]`.
- Diagnostic and session commands include `info`, `event`, `devices`, `doctor`, `commands`, `constants`, `batch FILE`, `session`, and `gui`. A session also accepts `logging` and `close`.

The `event` command returns `interrupt`, `mode`, and the three `data` words in Elcus USB event order. For interrupt 3 in BC or MT mode, the result precedes the base. For interrupt 1 in RT mode, the command word comes first. Linux converts the SDK union fields to that order.

In Python, use underscores in parameter names, for example `sub_addr=1` and `ctrl_code="DATA_RT_BC"`. Pass word arrays as lists of integers.
