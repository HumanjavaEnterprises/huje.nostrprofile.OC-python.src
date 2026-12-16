# nostr-profile

Nostr profile management for AI agents. Part of NSE (Nostr Secure Enclave), see https://nse.dev.

## Build & Test

```bash
pip install -e ".[dev]"
pytest -v
```

## Structure

- `src/nostr_profile/`: package source
  - `types.py`: Profile dataclass, field validation, metadata serialization, diff
  - `publish.py`: publish_profile, update_profile, publish_profile_to_relays, update_profile_on_relays (kind 0 replaceable events), ProfileClient (stateful identity+relay wrapper with redacted __repr__)
  - `read.py`: get_profile (fetch kind 0 from relay, verify-before-use)
- `tests/`: pytest suite
- `clawhub/`: ClawHub skill bundle
- `examples/`: runnable examples

## Conventions

- Python 3.10+, hatchling build, ruff linter (100 char line length)
- Dependency: `nostrkey>=0.3.8` only (needs `nostrkey.events.verify_event` for relay event verification)
- Import matches package name: `pip install nostr-profile` → `from nostr_profile import Profile`
- Kind 0 metadata is a replaceable event: publishing overwrites the previous profile
- `update_profile` fetches current, merges changes, republishes (no field clobbering; kind 0 keys the type does not model ride along in `Profile.extra`)
- Several relays: `publish_profile_to_relays` and `update_profile_on_relays` sign once and send the same event to every relay
- A relay that answers OK false raises `RuntimeError`
- `from_metadata` tolerates both `name` and `display_name` keys (client compatibility)
- URLs validated as HTTP/HTTPS, capped at 2048 chars
- NIP-05 and lud16 validated as user@domain.tld format
- Name max 100 chars, about max 2000 chars
- Relay queries capped at 100 events, relay calls time out after 15 seconds, relay URLs must be `wss://`
- `to_metadata` writes the keys in `extra` plus the non-empty modeled fields (a non-empty modeled field wins over the same key in `extra`)
- Version must be bumped in 5 places: pyproject.toml, __init__.py, clawhub/SKILL.md, clawhub/metadata.json, support_skills/nostr-profile-SKILL.md (`tests/test_doc_versions.py` checks the skill files)
