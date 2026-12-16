"""nostr-profile: Nostr profile management for OpenClaw AI agents."""

from .types import Profile
from .publish import (
    ProfileClient,
    publish_profile,
    publish_profile_to_relays,
    update_profile,
    update_profile_on_relays,
)
from .read import get_profile

__version__ = "0.2.5"

__all__ = [
    "Profile",
    "ProfileClient",
    "publish_profile",
    "update_profile",
    "publish_profile_to_relays",
    "update_profile_on_relays",
    "get_profile",
]
