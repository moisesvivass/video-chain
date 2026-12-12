from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.factories import NOW
from videochain.store.db import Database
from videochain.store.devices import PAIRING_LASTS, WRONG_CODES, DeviceRepo, PairingRefused, fingerprint


def repo(tmp_path: Path) -> DeviceRepo:
    return DeviceRepo(Database(tmp_path / "chain.db"))


def test_a_code_pairs_one_phone_once_and_only_fingerprints_are_kept(tmp_path: Path) -> None:
    devices = repo(tmp_path)
    code = devices.start_pairing(NOW)
    phone, key = devices.pair(code, "  Moi's   phone ", NOW)
    assert phone.name == "Moi's phone"
    assert devices.device_for(key, NOW + timedelta(days=30)) is not None
    with pytest.raises(PairingRefused):
        devices.pair(code, "again", NOW)
    rows = [*devices.db.conn.execute("SELECT * FROM devices"), *devices.db.conn.execute("SELECT * FROM pairings")]
    stored = " ".join(str(tuple(r)) for r in rows)
    assert key not in stored and code not in stored and fingerprint(key) in stored


def test_a_code_runs_out_and_a_new_one_ends_the_old(tmp_path: Path) -> None:
    devices = repo(tmp_path)
    late = devices.start_pairing(NOW)
    with pytest.raises(PairingRefused):
        devices.pair(late, "late", NOW + PAIRING_LASTS)
    first = devices.start_pairing(NOW)
    devices.start_pairing(NOW)
    with pytest.raises(PairingRefused):
        devices.pair(first, "old code", NOW)


def test_wrong_codes_end_the_open_pairing(tmp_path: Path) -> None:
    devices = repo(tmp_path)
    code = devices.start_pairing(NOW)
    for _ in range(WRONG_CODES):
        with pytest.raises(PairingRefused):
            devices.pair("guess", "x", NOW)
    with pytest.raises(PairingRefused):
        devices.pair(code, "the right code, too late", NOW)


def test_a_removed_phone_stops_at_once(tmp_path: Path) -> None:
    devices = repo(tmp_path)
    phone, key = devices.pair(devices.start_pairing(NOW), "phone", NOW)
    assert devices.remove(phone.id, NOW)
    assert devices.device_for(key, NOW) is None
    assert not devices.remove(phone.id, NOW)
    assert devices.paired() == []
    assert devices.device_for("", NOW) is None


def test_looking_at_a_code_does_not_use_it_but_a_wrong_one_counts(tmp_path: Path) -> None:
    devices = repo(tmp_path)
    code = devices.start_pairing(NOW)
    assert devices.pairing_open(code, NOW) and devices.pairing_open(code, NOW)
    for _ in range(WRONG_CODES):
        assert not devices.pairing_open("guess", NOW)
    assert not devices.pairing_open(code, NOW)
