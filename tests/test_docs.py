"""Docs and examples must agree with the code on how the key is handled."""

import importlib.util
from pathlib import Path

import pytest
from nostrkey import Identity

REPO = Path(__file__).resolve().parent.parent
SKILL_DOCS = [
    REPO / "clawhub" / "SKILL.md",
    REPO / "support_skills" / "nostr-profile-SKILL.md",
    REPO / "support_skills" / "TOOLS-snippet.md",
]
EXAMPLES = [
    REPO / "examples" / "publish_profile.py",
    REPO / "clawhub" / "examples" / "publish_profile.py",
]


@pytest.mark.parametrize("doc", SKILL_DOCS, ids=lambda p: p.name)
def test_skill_docs_never_tell_the_agent_to_ask_for_the_passphrase(doc):
    """The scripts read NOSTRKEY_PASSPHRASE; a passphrase typed in chat ends up in logs."""
    text = doc.read_text()
    assert "Ask for the passphrase" not in text
    assert "Never ask for the passphrase" in text


def _load_example(path):
    spec = importlib.util.spec_from_file_location("example_publish_profile", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.parent.parent.name if p.parent.parent != REPO else "repo")
def test_example_prefers_encrypted_identity_file(path, tmp_path, monkeypatch):
    saved = Identity.generate()
    identity_file = tmp_path / "my-identity.nostrkey"
    saved.save(str(identity_file), "test-passphrase")
    monkeypatch.setenv("NOSTRKEY_FILE", str(identity_file))
    monkeypatch.setenv("NOSTRKEY_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("NOSTR_NSEC", Identity.generate().nsec)

    assert _load_example(path).load_identity().public_key_hex == saved.public_key_hex


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.parent.parent.name if p.parent.parent != REPO else "repo")
def test_example_still_accepts_raw_nsec(path, monkeypatch):
    other = Identity.generate()
    monkeypatch.delenv("NOSTRKEY_PASSPHRASE", raising=False)
    monkeypatch.setenv("NOSTR_NSEC", other.nsec)

    assert _load_example(path).load_identity().public_key_hex == other.public_key_hex
