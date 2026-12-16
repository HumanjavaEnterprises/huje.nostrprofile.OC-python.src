"""Tests for the support_skills scripts, run in process against fake relays."""

import builtins
import json
import os
import runpy
import stat
import sys
from pathlib import Path

import pytest
from nostrkey import Identity

from tests.helpers import OWNER_PRIV, OWNER_PUB, FakeRelays, make_signed_event

SCRIPTS = Path(__file__).resolve().parent.parent / "support_skills"
PROFILE_FILE = "/home/openclaw/.openclaw/workspace/nostr-profile.json"
PUBLIC_FILE = "/home/openclaw/.openclaw/workspace/nostr-identity.json"
RELAYS = [
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.nostr.band",
    "wss://relay.nostrkey.com",
]


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """Redirect the scripts' hardcoded cache path to a temp file and stub the identity."""
    target = tmp_path / "nostr-profile.json"
    real_open, real_os_open = builtins.open, os.open

    def _redirect(path):
        return str(target) if path == PROFILE_FILE else path

    monkeypatch.setattr(builtins, "open", lambda p, *a, **k: real_open(_redirect(p), *a, **k))
    monkeypatch.setattr(os, "open", lambda p, *a, **k: real_os_open(_redirect(p), *a, **k))
    monkeypatch.setenv("NOSTRKEY_PASSPHRASE", "test-passphrase")
    monkeypatch.setattr(
        Identity, "load", classmethod(lambda cls, path, passphrase: Identity.from_hex(OWNER_PRIV))
    )
    return target


def _run(monkeypatch, script, *argv):
    monkeypatch.setattr(sys, "argv", [script, *argv])
    runpy.run_path(str(SCRIPTS / script), run_name="__main__")


def _mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_update_script_converges_diverged_relays(cache, monkeypatch):
    old = make_signed_event(OWNER_PRIV, {"name": "Old", "about": "old bio"}, created_at=1000)
    new = make_signed_event(
        OWNER_PRIV, {"name": "New", "about": "new bio", "display_name": "Newer"}, created_at=2000
    )
    relays = FakeRelays({RELAYS[0]: [old], RELAYS[1]: [new]}).install(monkeypatch)

    _run(monkeypatch, "update-profile.py", "--website", "https://example.com")

    published = {url: [ev.id for ev in relays.published[url]] for url in RELAYS}
    assert len({ids[0] for ids in published.values()}) == 1
    assert all(len(ids) == 1 for ids in published.values())
    assert json.loads(relays.published[RELAYS[0]][0].content) == {
        "name": "New",
        "about": "new bio",
        "display_name": "Newer",
        "website": "https://example.com",
    }


def test_update_script_writes_cache_0600(cache, monkeypatch):
    cache.write_text("{}")
    cache.chmod(0o644)
    FakeRelays({RELAYS[0]: [make_signed_event(OWNER_PRIV, {"name": "J5"})]}).install(monkeypatch)

    _run(monkeypatch, "update-profile.py", "--about", "hello")

    assert _mode(cache) == 0o600
    assert json.loads(cache.read_text())["about"] == "hello"


def test_setup_script_writes_cache_0600(cache, monkeypatch):
    relays = FakeRelays().install(monkeypatch)

    _run(monkeypatch, "setup-profile.py", "J5", "A bio")

    assert _mode(cache) == 0o600
    data = json.loads(cache.read_text())
    assert data["relays"] == RELAYS
    assert {relays.published[url][0].id for url in RELAYS} == {data["event_id"]}


def test_setup_script_tightens_existing_cache(cache, monkeypatch):
    cache.write_text("{}")
    cache.chmod(0o644)
    FakeRelays().install(monkeypatch)

    _run(monkeypatch, "setup-profile.py", "J5", "A bio")

    assert _mode(cache) == 0o600


def test_setup_script_exits_when_every_relay_rejects(cache, monkeypatch):
    FakeRelays(reject=RELAYS).install(monkeypatch)

    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, "setup-profile.py", "J5", "A bio")

    assert exc.value.code == 1
    assert not cache.exists()


def test_show_script_prints_relays_from_cache(cache, monkeypatch, capsys):
    cache.write_text(json.dumps({"name": "J5", "about": "", "relays": RELAYS[:2]}))
    monkeypatch.setattr(builtins, "open", _missing_identity(builtins.open))

    _run(monkeypatch, "show-profile.py")

    assert f"relays: {RELAYS[0]}, {RELAYS[1]}" in capsys.readouterr().out


def test_show_script_fetches_from_given_relay(cache, monkeypatch, capsys, tmp_path):
    identity = tmp_path / "nostr-identity.json"
    identity.write_text(json.dumps({"npub": "npub1test", "public_key_hex": OWNER_PUB}))
    real_open = builtins.open
    monkeypatch.setattr(
        builtins,
        "open",
        lambda p, *a, **k: real_open(str(identity) if p == PUBLIC_FILE else p, *a, **k),
    )
    FakeRelays({RELAYS[1]: [make_signed_event(OWNER_PRIV, {"name": "J5"})]}).install(monkeypatch)

    _run(monkeypatch, "show-profile.py", RELAYS[1])

    out = capsys.readouterr().out
    assert "name: J5" in out
    assert f"relay: {RELAYS[1]}" in out


def _missing_identity(real_open):
    def _open(p, *a, **k):
        if p == PUBLIC_FILE:
            raise FileNotFoundError(p)
        return real_open(p, *a, **k)

    return _open
