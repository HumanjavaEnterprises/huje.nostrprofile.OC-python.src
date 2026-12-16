"""Publish and update Nostr profiles on relays."""

import asyncio
import dataclasses
import json

from nostrkey import Identity
from nostrkey.events import NostrEvent
from nostrkey.relay import RelayClient

from .types import Profile, KIND_METADATA, PROFILE_FIELDS
from .read import get_profile, _get_profile_event, _profile_from_event

# Relay operations timeout (seconds)
_RELAY_TIMEOUT = 15


def _validate_relay_url(relay_url: str) -> None:
    """Reject relay URLs that are not secure WebSocket."""
    if not isinstance(relay_url, str) or not relay_url.startswith("wss://"):
        raise ValueError(
            f"relay_url must start with wss://, got {str(relay_url)[:40]!r}"
        )


class ProfileClient:
    """Convenience wrapper that holds an identity + relay for profile ops.

    Provides a stateful alternative to the bare functions. The __repr__
    is redacted so identity secrets never leak in logs or tracebacks.
    """

    def __init__(self, identity: Identity, relay_url: str) -> None:
        _validate_relay_url(relay_url)
        self._identity = identity
        self._relay_url = relay_url

    def __repr__(self) -> str:
        """Redacted repr: never expose identity secrets."""
        return (
            f"ProfileClient(pubkey={self._identity.public_key_hex[:8]}..., "
            f"relay_url={self._relay_url!r})"
        )

    @property
    def pubkey(self) -> str:
        """The identity's public key (hex)."""
        return self._identity.public_key_hex

    @property
    def relay_url(self) -> str:
        """The relay URL."""
        return self._relay_url

    async def publish(self, profile: Profile) -> str:
        """Publish a complete profile."""
        return await publish_profile(self._identity, profile, self._relay_url)

    async def update(self, **kwargs) -> str:
        """Update specific profile fields."""
        return await update_profile(self._identity, self._relay_url, **kwargs)

    async def get(self) -> Profile | None:
        """Fetch the current profile.

        Delegates to get_profile, which verifies every relay event
        (kind 0, correct author, valid id + signature) before trusting it.
        """
        return await get_profile(self._identity.public_key_hex, self._relay_url)


def _sign_profile(identity: Identity, profile: Profile) -> NostrEvent:
    """Sign a profile as a kind 0 event."""
    return identity.sign_event(
        kind=KIND_METADATA,
        content=json.dumps(profile.to_metadata()),
        tags=[],
    )


async def _publish_event(signed: NostrEvent, relay_url: str) -> None:
    """Send a signed event to one relay; raise if the relay does not accept it."""

    async def _publish():
        async with RelayClient(relay_url) as relay:
            return await relay.publish(signed)

    if not await asyncio.wait_for(_publish(), timeout=_RELAY_TIMEOUT):
        raise RuntimeError(f"Relay rejected the profile event: {relay_url}")


def _merge(existing: Profile | None, fields: dict) -> Profile:
    """Apply the non-None *fields* to *existing*, keeping everything else."""
    unknown = sorted(set(fields) - set(PROFILE_FIELDS))
    if unknown:
        raise TypeError(f"Unknown profile field(s): {', '.join(unknown)}")
    changes = {k: v for k, v in fields.items() if v is not None}
    if existing is None:
        if "name" not in changes:
            raise ValueError(
                "No existing profile found and no name provided. "
                "Use publish_profile() to create a new profile."
            )
        return Profile(**changes)
    # A field set here replaces any value kept in extra under the same key.
    extra = {k: v for k, v in existing.extra.items() if k not in changes}
    return dataclasses.replace(existing, **changes, extra=extra)


async def publish_profile(
    identity: Identity,
    profile: Profile,
    relay_url: str,
) -> str:
    """Publish a complete profile to a relay.

    This replaces any existing profile for this identity. Kind 0 events
    are replaceable: the relay keeps only the latest one.

    Args:
        identity: The NostrKey identity to publish as.
        profile: The profile to publish.
        relay_url: The relay URL to publish to.

    Returns:
        The event ID of the published profile.

    Raises:
        RuntimeError: If the relay rejects the event.
    """
    _validate_relay_url(relay_url)
    signed = _sign_profile(identity, profile)
    await _publish_event(signed, relay_url)
    return signed.id


async def publish_profile_to_relays(
    identity: Identity,
    profile: Profile,
    relay_urls: list[str],
) -> tuple[str, dict[str, str]]:
    """Sign a profile once and publish that same event to every relay.

    Args:
        identity: The NostrKey identity to publish as.
        profile: The profile to publish.
        relay_urls: The relay URLs to publish to.

    Returns:
        (event_id, failed), where failed maps each relay that did not
        accept the event to the error message.

    Raises:
        RuntimeError: If no relay accepted the event.
    """
    relay_urls = list(relay_urls)
    if not relay_urls:
        raise ValueError("relay_urls must contain at least one relay")
    for relay_url in relay_urls:
        _validate_relay_url(relay_url)

    signed = _sign_profile(identity, profile)
    results = await asyncio.gather(
        *[_publish_event(signed, url) for url in relay_urls],
        return_exceptions=True,
    )
    failed = {
        url: str(result) or type(result).__name__
        for url, result in zip(relay_urls, results)
        if isinstance(result, BaseException)
    }
    if len(failed) == len(relay_urls):
        details = "; ".join(f"{url}: {err}" for url, err in failed.items())
        raise RuntimeError(f"Could not publish profile to any relay ({details})")
    return signed.id, failed


async def update_profile(
    identity: Identity,
    relay_url: str,
    name: str | None = None,
    about: str | None = None,
    picture: str | None = None,
    banner: str | None = None,
    nip05: str | None = None,
    lud16: str | None = None,
    website: str | None = None,
) -> str:
    """Update specific profile fields without clobbering the rest.

    Fetches the current profile from the relay, merges in the provided
    fields, validates the result, and publishes the updated profile.
    Kind 0 keys the Profile type does not model are carried over unchanged.

    Args:
        identity: The NostrKey identity to update.
        relay_url: The relay URL to read from and publish to.
        name: New display name (or None to keep current).
        about: New bio (or None to keep current).
        picture: New avatar URL (or None to keep current).
        banner: New banner URL (or None to keep current).
        nip05: New NIP-05 identifier (or None to keep current).
        lud16: New Lightning address (or None to keep current).
        website: New website URL (or None to keep current).

    Returns:
        The event ID of the updated profile.

    Raises:
        ValueError: If no existing profile is found and name is not provided.
        RuntimeError: If the relay rejects the event.
    """
    existing = await get_profile(identity.public_key_hex, relay_url)
    updated = _merge(
        existing,
        {
            "name": name, "about": about, "picture": picture, "banner": banner,
            "nip05": nip05, "lud16": lud16, "website": website,
        },
    )
    return await publish_profile(identity, updated, relay_url)


async def update_profile_on_relays(
    identity: Identity,
    relay_urls: list[str],
    **fields: str | None,
) -> tuple[str, dict[str, str]]:
    """Update profile fields on several relays without letting them diverge.

    Reads the profile from every relay, takes the newest verified one,
    merges the fields into it once, and publishes that one signed event to
    every relay.

    Args:
        identity: The NostrKey identity to update.
        relay_urls: The relay URLs to read from and publish to.
        **fields: The same fields update_profile takes.

    Returns:
        (event_id, failed), as publish_profile_to_relays.

    Raises:
        ValueError: If no existing profile is found and name is not provided.
        RuntimeError: If no profile was found and a relay could not be read
            (publishing then could overwrite a profile that was not seen),
            or if no relay accepted the event.
    """
    relay_urls = list(relay_urls)
    events = await asyncio.gather(
        *[_get_profile_event(identity.public_key_hex, url) for url in relay_urls],
        return_exceptions=True,
    )
    unread = [url for url, event in zip(relay_urls, events) if isinstance(event, BaseException)]
    found = [event for event in events if event is not None and not isinstance(event, BaseException)]
    if unread and not found:
        raise RuntimeError(
            "Could not read the current profile from "
            f"{', '.join(unread)}; not publishing over a profile that was not read"
        )
    newest = max(found, key=lambda event: event.created_at, default=None)
    existing = None if newest is None else _profile_from_event(newest)
    return await publish_profile_to_relays(identity, _merge(existing, fields), relay_urls)
