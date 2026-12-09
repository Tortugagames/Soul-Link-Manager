# V5 persistent lobby – development checklist

Base: V4.6.3. Main stays on the last verified release until all acceptance gates pass.
This branch is not an installable V5 release yet.

## Implemented foundation (verify in CI)
- Per-profile persistent identity; distinct per-lobby records and owner/guest roles.
- Atomic local JSON, previous valid recovery copy and host deletion tombstones.
- Guest claim and credential verification, host-authoritative read-only cache.
- Offline state strips presence and live snapshots; durable run/death/assignment data stays.
- Fresh-view projection hides stale living tracked pairs without erasing durable identities.
- Shared seed job domain model: prepare, install, commit or rollback. No game files touched by this model.

## Integration checklist (not yet implemented)
- Host/guest HTTP protocol upgrade, authenticated membership and explicit deletion notification; auto reconnect with host-address edit.
- Lobby list, create/name, resume, join, leave, host-only delete using existing V4.6 design. Keep native Windows caption and theme.
- Host autosave + guest cache on accepted state; handle corrupt/missing files visibly; never overwrite existing tracker on startup.
- Bind each lobby to its own local ROM and save profile. Verify safe Azahar profile switching; block start/reset if paths do not belong to selected lobby. Do not copy personal ROMs into GitHub.
- New-session fresh snapshots from both peers before tabs unlock; respect save-based box freshness, preserve manual assignments and graveyard, correct badges from valid samples; KO only from valid observed transitions.
- Joint seed job: both closed and both available; local preflight; prepare ROM and starter data without modifying old files; durable install/rollback journal per peer; explicit acknowledgments; crash/reconnect reconciliation; no automatic emulator start until both committed.
- Bot lifecycle: persistent isolated test lobby, reconnect, failure and recovery, shared run, deletion, no real game data touched.
- Updater allowlist/manifest includes new production modules; V5 version bump only for final candidate.
- Windows full suite, UI/manual acceptance, two-peer protocol and restart tests, real ROM/saves test. No release on unverified data-loss path.

## Limits
Box inventory follows last valid in-game save, not arbitrary memory reads. The host must be reachable for active sessions; changed address may require editing. The existing LAN/private VPN transport is not internet-wide secure transport; do not expose raw HTTP to the public internet.
