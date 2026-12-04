# Copyright University of Bologna - ETH Zurich 2026
# Licensed under Apache v2.0 see LICENSE for details.
#
# SPDX-License-Identifier: Apache-2.0

"""
BioGAP-Ultra USB medium (board_config): SLIP framing, start/stop sequences,
reply parsing, interface selection, port filter. No hardware needed.

Run: uv run --with pytest python -m pytest tests
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from biogui.platforms.biogapultra import board_config as bc
from biogui.utils import InterfaceModule
from biogui.views.data_source_config_dialog import _loadInterfaceFromFile

C0, DB = 0xC0, 0xDB


def _module(start, stop) -> InterfaceModule:
    return InterfaceModule(
        packetSize=211,
        startSeq=list(start),
        stopSeq=list(stop),
        sigInfo={"emg": {"fs": 500, "nCh": 16}},
        decodeFn=lambda data: {},
    )


def _cfg(medium: int, exg: int = bc.EXG_EMG) -> dict:
    return {**bc.default_board_config(), "medium": medium, "exg": exg}


# ── SLIP ───────────────────────────────────────────────────────────────────

def test_slip_frame_escapes_end_and_esc():
    assert bc.slip_frame(bytes([0x34, C0, DB, 0x01])) == bytes(
        [C0, 0x34, DB, 0xDC, DB, 0xDD, 0x01, C0]
    )


@pytest.mark.parametrize(
    "payload", [bytes([52, 6, 1]), bytes(range(256)), bytes([C0, C0, DB, DB]), bytes([DB, 0xDC])]
)
def test_slip_round_trip(payload):
    frame = bc.slip_frame(payload)
    assert C0 not in frame[1:-1]
    assert bc.slip_unframe(frame) == payload


@pytest.mark.parametrize(
    "frame",
    [b"", bytes([C0]), bytes([1, 2, C0]), bytes([C0, 1, C0, 2, C0]), bytes([C0, DB, 1, C0])],
)
def test_slip_unframe_rejects_non_frames(frame):
    assert bc.slip_unframe(frame) is None


# ── Start / stop sequences ─────────────────────────────────────────────────

START = [bytes([29]), bytes([41, C0, DB]), 0.5, bytes([37, 1, 2])]
STOP = [bytes([42]), bytes([38])]


def test_ble_unchanged():
    m = bc.apply_board_config(_module(START, STOP), _cfg(bc.MEDIUM_BLE))
    assert m.startSeq == START
    assert m.stopSeq == STOP
    assert m.startReply is None


def test_sd_prefix_only():
    m = bc.apply_board_config(_module(START, STOP), _cfg(bc.MEDIUM_SD))
    assert m.startSeq == [bytes([52, 3, 1]), bc.START_SEQ_DELAY_S, *START]
    assert m.stopSeq == STOP
    assert m.startReply == (0x34, 3)


def test_usb_sequences_byte_exact():
    m = bc.apply_board_config(_module(START, STOP), _cfg(bc.MEDIUM_USB))
    assert m.startSeq == [
        bytes([C0, 52, 6, 1, C0]),
        bc.START_SEQ_DELAY_S,
        bytes([C0, 29, C0]),
        bytes([C0, 41, DB, 0xDC, DB, 0xDD, C0]),
        0.5,
        bytes([C0, 37, 1, 2, C0]),
    ]
    assert m.stopSeq == [
        bytes([C0, 42, C0]),
        bytes([C0, 38, C0]),
        bc.STOP_SEQ_RESTORE_DELAY_S,
        bytes([C0, 52, 1, 1, C0]),
    ]
    assert m.startReply == (0x34, 3)
    assert m.sigInfo["emg"]["extras"]["biogap_medium"] == "usb"


def test_usb_idempotent_and_reversible():
    usb = bc.apply_board_config(_module(START, STOP), _cfg(bc.MEDIUM_USB))
    again = bc.apply_board_config(usb, _cfg(bc.MEDIUM_USB))
    assert (again.startSeq, again.stopSeq) == (usb.startSeq, usb.stopSeq)
    ble = bc.apply_board_config(usb, _cfg(bc.MEDIUM_BLE))
    assert (ble.startSeq, ble.stopSeq, ble.startReply) == (START, STOP, None)
    sd = bc.apply_board_config(usb, _cfg(bc.MEDIUM_SD))
    assert sd.startSeq == [bytes([52, 3, 1]), bc.START_SEQ_DELAY_S, *START]
    assert sd.stopSeq == STOP


def test_usb_on_real_ble_interfaces():
    """Every "ble" interface: USB wraps each command, BLE afterwards restores it exactly."""
    entries = [e for e in bc.load_catalog() if e.medium == "ble"]
    assert entries
    for entry in entries:
        module, err = _loadInterfaceFromFile(entry.path)
        assert module is not None, f"{entry.path.name}: {err}"
        usb = bc.apply_board_config(module, _cfg(bc.MEDIUM_USB, bc.exg_for(entry.modalities)))
        for item in [*usb.startSeq, *usb.stopSeq]:
            if isinstance(item, bytes):
                payload = bc.slip_unframe(item)
                assert payload is not None and 1 <= len(payload) <= 234, entry.path.name
        ble = bc.apply_board_config(usb, None)
        assert ble.startSeq == list(module.startSeq), entry.path.name
        assert ble.stopSeq == list(module.stopSeq), entry.path.name


# ── Reply, selection, ports ────────────────────────────────────────────────

def test_find_reply_usb():
    assert bc.find_reply(bytes([0x55, 0x34, 1, 6])) == (1, 6)
    assert bc.find_reply(bytes([0x34, 4, 1])) == (4, 1)
    assert bc.find_reply(bytes([0x34, 1, 7])) is None


def test_usb_selects_ble_interfaces():
    assert bc.medium_for("usb", preview=False) == bc.MEDIUM_USB == 6
    assert bc.interface_kind(bc.MEDIUM_USB) == "ble"
    catalog = bc.load_catalog()
    for mods in ({"emg"}, {"emg", "us", "imu"}, {"imu"}):
        usb, err = bc.select_interface(catalog, mods, bc.MEDIUM_USB)
        ble, _ = bc.select_interface(catalog, mods, bc.MEDIUM_BLE)
        assert usb is not None and usb == ble, err


@dataclass
class _PortInfo:
    name: str
    vid: int | None
    pid: int | None

    def portName(self):
        return self.name

    def hasVendorIdentifier(self):
        return self.vid is not None

    def hasProductIdentifier(self):
        return self.pid is not None

    def vendorIdentifier(self):
        return self.vid or 0

    def productIdentifier(self):
        return self.pid or 0


def test_usb_ports_by_vid_pid():
    infos = [
        _PortInfo("COM25", 0x1915, 0x520F),  # BLE dongle / MCUboot
        _PortInfo("COM7", 0x1915, 0x5B10),  # board
        _PortInfo("COM1", None, None),
        _PortInfo("COM9", 0x2FE3, 0x5B10),
    ]
    assert bc.usb_ports(infos) == ["COM7"]
