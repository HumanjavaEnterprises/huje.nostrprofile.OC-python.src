# Changelog

## [0.2.6] - 2026-12-16

### Fixed

- `support_skills/show-profile.py` shows the relays recorded in the local cache. Before, it read a `relay` key the setup and update scripts never write, so it always showed the default relay.
- `support_skills/show-profile.py` with a relay argument and no cache now fetches the profile from that relay. Before, it printed "No profile found".
- Docstrings in `types.py` now match the code: `name` is the required field, URL fields accept HTTP or HTTPS, `from_metadata` falls back to `display_name` and truncates long values, and `diff` compares only the modeled fields.

### Changed

- Docs, examples and package metadata describe the library for AI agents in general. Homepage and Documentation point to https://nse.dev.

## [0.2.5] - 2026-12-16

### Security

- `publish_profile` and `update_profile` raise `RuntimeError` when the relay rejects the event. Before, a rejected profile was reported as published.
- `update_profile` keeps kind 0 keys the `Profile` type does not model (`display_name`, `lud06`, `bot` and any others) in the new `Profile.extra` and writes them back unchanged. Before, an update dropped them.
- `update_profile` also keeps a modeled field whose value fails this library's validation (a `website` without a scheme, a non-HTTP `picture` URL, a malformed `lud16`). The field reads as empty on the `Profile`, the value as read is kept in `Profile.extra`, and it is written back unless the update sets that field. Before, such a value was dropped on the next update.
- `support_skills/update-profile.py` reads the newest verified profile across the relays, merges once and publishes the same signed event to every relay. Before, it merged per relay, so relays could end up with different profiles. If no profile is found and a relay could not be read, it stops and publishes nothing.
- `support_skills/setup-profile.py` signs once and publishes the same event to every relay.
- Both scripts write the local profile cache with mode 0600.
- The SKILL docs now say one thing about the passphrase: never ask for it. It is read from the `NOSTRKEY_PASSPHRASE` environment variable.
- The examples load the encrypted identity file first (`NOSTRKEY_FILE`, `NOSTRKEY_PASSPHRASE`). A raw `NOSTR_NSEC` still works as a fallback.
- Requires `nostrkey>=0.3.8`: relay events are verified in `subscribe`, publish matches the relay's OK by event id, and plaintext `ws://` relays are rejected.

### Added

- `publish_profile_to_relays` and `update_profile_on_relays`: sign once, publish the same event to several relays, and report which relays failed.
- `Profile.extra` and `nostr_profile.types.PROFILE_FIELDS`.

## [0.2.4] - 2026-12-16

### Changed

- Adopted the shared open source repo standard: SECURITY.md with private GitHub reporting, CONTRIBUTING.md, CODE_OF_CONDUCT.md, issue and pull request templates, and a Support section in the README. All contact goes through GitHub.
- Punctuation cleanup across docs, comments and messages. No behavior change.

## [0.2.3] - 2026-12-16

### Fixed

- Replaced the retired NostrKeep relay default with `wss://relay.nostrkey.com` in the support scripts, examples, SKILL docs and ClawHub metadata. Kind 0 profiles are accepted and served there without AUTH. Added a test that fails if a shipped file names the retired relay.

## [0.2.2] - 2026-07-21

### Security

- **Transitive `cryptography` CVE fix.** `cryptography` reaches this package
  only via `nostrkey`, which previously capped `cryptography<45.0` and shipped
  the vulnerable 44.0.3 (four advisories: PYSEC-2026-35, PYSEC-2026-2141,
  GHSA-537c-gmf6-5ccf, and a related OpenSSL fix). The `nostrkey` floor is
  raised to `>=0.3.5`, whose lifted ceiling resolves `cryptography` 49.0.0.

### Changed

- `nostrkey` dependency floor raised from `>=0.3.0` to `>=0.3.5`. Verified
  against the local nostrkey 0.3.5 build: full suite and `pip-audit` green on
  `cryptography` 49.

## [0.2.1] - 2026-07-19

### Reconciliation

- Reconciled the local repo with PyPI, which was ahead at `0.2.0`. The
  published `0.2.0` (built from earlier March work) introduced `ProfileClient`
  but did **not** contain the July `get_profile` verify-before-use security
  fix. This release merges both: it adds `ProfileClient` **and** keeps the
  relay event verification.

### Added

- `ProfileClient`: stateful convenience wrapper holding an identity + relay
  URL, exposing `publish`, `update`, and `get`. Its `__repr__` is redacted
  (truncated pubkey + relay URL only) so identity secrets never leak in logs
  or tracebacks. `get()` delegates to the verified `get_profile`.

### Changed

- `nostrkey` dependency floor raised to `>=0.3.0` (required for
  `nostrkey.events.verify_event`, used by the July security fix).

## [0.1.10] - 2026-07-17

### Security

- `get_profile` now verifies every event a relay returns before trusting it:
  the event must be kind 0, authored by the requested pubkey, and carry a
  valid id and signature (`nostrkey.events.verify_event`). Events failing any
  check are skipped; if none survive, `get_profile` returns `None`.
  Previously the first event returned by the relay was parsed blindly, so a
  malicious or buggy relay could substitute an arbitrary event as the
  "profile", and because `update_profile` merges the fetched profile and
  re-signs it under the caller's key, forged relay data (e.g. a scam `lud16`
  or `nip05`) could be re-published under the agent's own identity.
- Among valid events, the newest `created_at` wins (kind 0 is replaceable).
- `update_profile` is protected automatically since it consumes
  `get_profile`'s verified output. No API signature or return-type changes.
