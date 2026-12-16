"""Tests for publish_profile and update_profile with mocked relay."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from nostrkey import Identity

from nostr_profile.types import Profile
from nostr_profile.publish import (
    publish_profile,
    publish_profile_to_relays,
    update_profile,
    update_profile_on_relays,
)

from tests.helpers import OWNER_PRIV, FakeRelays, make_signed_event


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_identity(pubkey_hex: str = "ab" * 32) -> MagicMock:
    """Create a mock Identity that returns a signed event."""
    identity = MagicMock()
    identity.public_key_hex = pubkey_hex

    signed = SimpleNamespace(id="event123")
    identity.sign_event.return_value = signed
    return identity


def _mock_relay_client(events=None):
    """Return a patch context that replaces RelayClient with an async mock.

    If *events* is provided, relay.subscribe yields those events.
    """
    relay = AsyncMock()
    relay.publish = AsyncMock()

    async def _subscribe(filters):
        for ev in (events or []):
            yield ev

    relay.subscribe = _subscribe

    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=relay)
    ctx.__aexit__ = AsyncMock(return_value=False)

    return patch("nostr_profile.publish.RelayClient", return_value=ctx), relay


# ---------------------------------------------------------------------------
# publish_profile
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_publish_profile_returns_event_id():
    identity = _make_identity()
    profile = Profile(name="Johnny5", about="AI companion")
    patcher, relay = _mock_relay_client()

    with patcher:
        event_id = await publish_profile(identity, profile, "wss://relay.example.com")

    assert event_id == "event123"


@pytest.mark.asyncio
async def test_publish_profile_signs_kind_0():
    identity = _make_identity()
    profile = Profile(name="Johnny5")
    patcher, relay = _mock_relay_client()

    with patcher:
        await publish_profile(identity, profile, "wss://relay.example.com")

    identity.sign_event.assert_called_once()
    call_kwargs = identity.sign_event.call_args
    assert call_kwargs.kwargs.get("kind") == 0 or call_kwargs[1].get("kind") == 0


@pytest.mark.asyncio
async def test_publish_profile_content_is_valid_json():
    identity = _make_identity()
    profile = Profile(name="Johnny5", about="bot", website="https://example.com")
    patcher, relay = _mock_relay_client()

    with patcher:
        await publish_profile(identity, profile, "wss://relay.example.com")

    content_arg = identity.sign_event.call_args.kwargs.get("content")
    if content_arg is None:
        content_arg = identity.sign_event.call_args[1].get("content")
    data = json.loads(content_arg)
    assert data["name"] == "Johnny5"
    assert data["about"] == "bot"
    assert data["website"] == "https://example.com"
    assert "picture" not in data  # empty fields excluded


@pytest.mark.asyncio
async def test_publish_profile_calls_relay_publish():
    identity = _make_identity()
    profile = Profile(name="Johnny5")
    patcher, relay = _mock_relay_client()

    with patcher:
        await publish_profile(identity, profile, "wss://relay.example.com")

    relay.publish.assert_awaited_once()


# ---------------------------------------------------------------------------
# update_profile: merges with existing
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_update_profile_merges_fields():
    """Updating 'about' should preserve existing name and other fields."""
    identity = _make_identity()

    with patch("nostr_profile.publish.get_profile", new_callable=AsyncMock) as mock_get, \
         patch("nostr_profile.publish.RelayClient") as mock_rc:

        mock_get.return_value = Profile(
            name="Johnny5", about="v1", picture="https://example.com/pic.png"
        )

        relay = AsyncMock()
        relay.publish = AsyncMock()
        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=relay)
        ctx.__aexit__ = AsyncMock(return_value=False)
        mock_rc.return_value = ctx

        await update_profile(identity, "wss://relay.example.com", about="v2")

    # sign_event was called with merged content
    content_arg = identity.sign_event.call_args.kwargs.get("content")
    if content_arg is None:
        content_arg = identity.sign_event.call_args[1].get("content")
    data = json.loads(content_arg)
    assert data["name"] == "Johnny5"
    assert data["about"] == "v2"
    assert data["picture"] == "https://example.com/pic.png"


@pytest.mark.asyncio
async def test_update_profile_no_existing_with_name():
    """When no existing profile, update_profile creates one if name given."""
    identity = _make_identity()

    with patch("nostr_profile.publish.get_profile", new_callable=AsyncMock) as mock_get, \
         patch("nostr_profile.publish.RelayClient") as mock_rc:

        mock_get.return_value = None

        relay = AsyncMock()
        relay.publish = AsyncMock()
        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=relay)
        ctx.__aexit__ = AsyncMock(return_value=False)
        mock_rc.return_value = ctx

        event_id = await update_profile(
            identity, "wss://relay.example.com",
            name="NewBot", about="Fresh profile"
        )

    assert event_id == "event123"
    content_arg = identity.sign_event.call_args.kwargs.get("content")
    if content_arg is None:
        content_arg = identity.sign_event.call_args[1].get("content")
    data = json.loads(content_arg)
    assert data["name"] == "NewBot"
    assert data["about"] == "Fresh profile"


@pytest.mark.asyncio
async def test_update_profile_no_existing_no_name_raises():
    """Without existing profile or name, update_profile must raise."""
    identity = _make_identity()

    with patch("nostr_profile.publish.get_profile", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None

        with pytest.raises(ValueError, match="No existing profile"):
            await update_profile(identity, "wss://relay.example.com", about="orphan bio")


@pytest.mark.asyncio
async def test_update_profile_only_changes_specified_fields():
    """Fields not passed should remain unchanged."""
    identity = _make_identity()

    with patch("nostr_profile.publish.get_profile", new_callable=AsyncMock) as mock_get, \
         patch("nostr_profile.publish.RelayClient") as mock_rc:

        mock_get.return_value = Profile(
            name="Johnny5",
            about="original bio",
            nip05="j5@example.com",
            lud16="j5@example.com",
        )

        relay = AsyncMock()
        relay.publish = AsyncMock()
        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=relay)
        ctx.__aexit__ = AsyncMock(return_value=False)
        mock_rc.return_value = ctx

        await update_profile(identity, "wss://relay.example.com", website="https://new.site")

    content_arg = identity.sign_event.call_args.kwargs.get("content")
    if content_arg is None:
        content_arg = identity.sign_event.call_args[1].get("content")
    data = json.loads(content_arg)
    assert data["name"] == "Johnny5"
    assert data["about"] == "original bio"
    assert data["nip05"] == "j5@example.com"
    assert data["lud16"] == "j5@example.com"
    assert data["website"] == "https://new.site"


# ---------------------------------------------------------------------------
# Relay rejection
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_publish_profile_raises_when_relay_rejects():
    """An OK false from the relay must not be reported as a published profile."""
    identity = _make_identity()
    patcher, relay = _mock_relay_client()
    relay.publish = AsyncMock(return_value=False)

    with patcher:
        with pytest.raises(RuntimeError, match="rejected"):
            await publish_profile(identity, Profile(name="Johnny5"), "wss://relay.example.com")


# ---------------------------------------------------------------------------
# Fields the Profile type does not model, and several relays
# ---------------------------------------------------------------------------

RELAY_A = "wss://a.example.com"
RELAY_B = "wss://b.example.com"
RELAY_C = "wss://c.example.com"


def _owner():
    return Identity.from_hex(OWNER_PRIV)


def _content(event):
    return json.loads(event.content)


@pytest.mark.asyncio
async def test_update_profile_preserves_unmodeled_fields(monkeypatch):
    existing = {
        "name": "Johnny5",
        "display_name": "Johnny Five",
        "about": "v1",
        "lud06": "lnurl1example",
        "bot": True,
        "custom_key": {"nested": [1, 2]},
    }
    relays = FakeRelays({RELAY_A: [make_signed_event(OWNER_PRIV, existing)]}).install(monkeypatch)

    await update_profile(_owner(), RELAY_A, about="v2")

    assert _content(relays.published[RELAY_A][0]) == {**existing, "about": "v2"}


@pytest.mark.asyncio
async def test_update_profile_keeps_modeled_fields_that_fail_validation(monkeypatch):
    """Values another client wrote that this library would reject survive an update."""
    existing = {
        "name": "Johnny5",
        "website": "example.com",
        "lud16": "not an address",
        "picture": "ipfs://bafyexample",
    }
    relays = FakeRelays({RELAY_A: [make_signed_event(OWNER_PRIV, existing)]}).install(monkeypatch)

    await update_profile(_owner(), RELAY_A, about="v2")

    assert _content(relays.published[RELAY_A][0]) == {**existing, "about": "v2"}


@pytest.mark.asyncio
async def test_update_profile_can_replace_or_clear_a_field_that_failed_validation(monkeypatch):
    existing = {"name": "Johnny5", "website": "example.com", "picture": "ipfs://bafyexample"}
    relays = FakeRelays({RELAY_A: [make_signed_event(OWNER_PRIV, existing)]}).install(monkeypatch)

    await update_profile(_owner(), RELAY_A, website="https://example.com", picture="")

    assert _content(relays.published[RELAY_A][0]) == {
        "name": "Johnny5", "website": "https://example.com",
    }


@pytest.mark.asyncio
async def test_update_on_relays_publishes_one_event_from_newest(monkeypatch):
    """Diverged relays converge: read newest, merge once, same event everywhere."""
    old = make_signed_event(OWNER_PRIV, {"name": "Old", "about": "old bio"}, created_at=1000)
    new = make_signed_event(
        OWNER_PRIV, {"name": "New", "about": "new bio", "bot": True}, created_at=2000
    )
    relays = FakeRelays({RELAY_A: [old], RELAY_B: [new], RELAY_C: []}).install(monkeypatch)

    event_id, failed = await update_profile_on_relays(
        _owner(), [RELAY_A, RELAY_B, RELAY_C], website="https://example.com"
    )

    assert failed == {}
    for url in (RELAY_A, RELAY_B, RELAY_C):
        assert [ev.id for ev in relays.published[url]] == [event_id]
    assert _content(relays.published[RELAY_A][0]) == {
        "name": "New", "about": "new bio", "bot": True, "website": "https://example.com",
    }


@pytest.mark.asyncio
async def test_update_on_relays_reports_rejecting_relay(monkeypatch):
    event = make_signed_event(OWNER_PRIV, {"name": "Johnny5"})
    relays = FakeRelays({RELAY_A: [event]}, reject=[RELAY_B]).install(monkeypatch)

    event_id, failed = await update_profile_on_relays(_owner(), [RELAY_A, RELAY_B], about="hi")

    assert list(failed) == [RELAY_B]
    assert "rejected" in failed[RELAY_B]
    assert relays.published[RELAY_A][0].id == event_id


@pytest.mark.asyncio
async def test_update_on_relays_raises_when_every_relay_fails(monkeypatch):
    event = make_signed_event(OWNER_PRIV, {"name": "Johnny5"})
    FakeRelays({RELAY_A: [event]}, reject=[RELAY_A, RELAY_B]).install(monkeypatch)

    with pytest.raises(RuntimeError, match="any relay"):
        await update_profile_on_relays(_owner(), [RELAY_A, RELAY_B], about="hi")


@pytest.mark.asyncio
async def test_update_on_relays_will_not_overwrite_unreadable_profile(monkeypatch):
    """No profile found plus a failed read must not publish a bare new profile."""
    relays = FakeRelays({RELAY_A: []}, down=[RELAY_B]).install(monkeypatch)

    with pytest.raises(RuntimeError, match="Could not read"):
        await update_profile_on_relays(_owner(), [RELAY_A, RELAY_B], name="Fresh")

    assert relays.published == {}


@pytest.mark.asyncio
async def test_update_on_relays_rejects_unknown_field(monkeypatch):
    FakeRelays({RELAY_A: [make_signed_event(OWNER_PRIV, {"name": "J"})]}).install(monkeypatch)

    with pytest.raises(TypeError, match="extra"):
        await update_profile_on_relays(_owner(), [RELAY_A], extra={"x": 1})


@pytest.mark.asyncio
async def test_publish_to_relays_requires_wss_and_a_relay():
    with pytest.raises(ValueError, match="wss://"):
        await publish_profile_to_relays(_owner(), Profile(name="J"), ["ws://a.example.com"])
    with pytest.raises(ValueError, match="at least one"):
        await publish_profile_to_relays(_owner(), Profile(name="J"), [])
