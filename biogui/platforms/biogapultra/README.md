# BioGAP-Ultra in BioGUI

Pick the platform `biogapultra` in the data source dialog. The BioGAP-Ultra box sets the
communication medium and the sensing modalities; the interface file is selected from the
ticks (see `board_config.py`).

## Media

| Choice | Data source | How the board is set |
|---|---|---|
| Serial port (BLE dongle) | serial port of the dongle | nothing sent (the board boots on BLE) |
| USB cable (direct) | serial port of the board itself | `[52, 6, exg]` first in the start sequence, `[52, 1, exg]` last in the stop sequence |
| Wi-Fi | TCP client (ESP SoftAP) | `[52, 2, exg]` over the dongle at OK |
| SD card | serial port of the dongle | `[52, 3/5, exg]` over the dongle at OK and first in the start sequence |

## USB cable (direct)

The board streams over its own micro-USB port (CDC-ACM serial port) instead of BLE. It sends
the same bytes as the BLE dongle, so the same interfaces, decoders and saved files are used.
Needs firmware with USB streaming (medium 6); older firmware answers "not compiled" and no
data arrives.

- **Port:** the board enumerates as USB `1915:5B10`, product "BioGAP". The BLE dongle and
  the bootloader use `1915:520F`. With "USB cable (direct)" selected, the dialog selects the
  board's port in the serial port list; press **Find board port** after plugging the cable
  in. OK is refused for a port that is not a BioGAP board, so commands can't reach the
  dongle by mistake. The baud rate is ignored.
- **Commands** go out as SLIP frames (RFC 1055: `0xC0`, payload with `0xC0` → `0xDB 0xDC`
  and `0xDB` → `0xDB 0xDD`, `0xC0`), one frame per command, because a USB byte stream has
  no message boundaries. The data from the board is not framed.
- **Back to BLE:** the stop sequence ends with `[52, 1, exg]`, and the board also returns
  to BLE when the port is closed while idle. BLE stays connected during a USB session.
- **Power and safety:** a USB cable also charges the battery. USB ties the electrodes'
  ground to the computer: for recordings on people, run the laptop on battery or use a
  USB isolator (full speed).
