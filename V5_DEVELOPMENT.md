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
- V5 HTTP service and client: authenticated fixed membership, local host storage, guest cache, timeout, reconnect/session epoch, live readiness, idempotent shared-seed acknowledgments and active deletion notice. Loopback integration tests; not connected to Tk yet.
- Local seed transaction module: isolated generation, same-volume backups, persistent recovery journal, rollback and commit cleanup. Tested with synthetic ROM/save files; not wired into the live UI.
- Local game profile module: unique ROM output per lobby, journaled same-volume parking/restore of the Y save archive, explicit existing-seed copy, run-token-bound ROM checks. Synthetic filesystem tests; no real emulator verification yet.
- Seed participant coordinator links local transaction and distributed job phases; end-to-end two-PC synthetic tests for success, failure and restart rollback. First shared seed stays Run 1.

## Integration checklist (not yet implemented)
- Wire V5 HTTP service into the manager and implement host-address edit; deletion notification when a host deletes while offline still needs a discovery/revocation mechanism.
- Lobby list, create/name, resume, join, leave, host-only delete using existing V4.6 design. Keep native Windows caption and theme.
- Host autosave + guest cache on accepted state; handle corrupt/missing files visibly; never overwrite existing tracker on startup.
- Wire local game profiles into the UI/launch/reader/seed controller; verify safe switching with a real Azahar installation. Block start/reset if paths do not belong to selected lobby. Do not copy personal ROMs into GitHub.
- New-session fresh snapshots from both peers before tabs unlock; respect save-based box freshness, preserve manual assignments and graveyard, correct badges from valid samples; KO only from valid observed transitions.
- Wire the tested seed participant into Tk workers/poll, local preflight and acknowledgments; no automatic emulator start until both committed. Test real Randomizer and Azahar.
- Bot lifecycle: persistent isolated test lobby, reconnect, failure and recovery, shared run, deletion, no real game data touched.
- Updater allowlist/manifest includes new production modules; V5 version bump only for final candidate.
- Windows full suite, UI/manual acceptance, two-peer protocol and restart tests, real ROM/saves test. No release on unverified data-loss path.

## Limits
Box inventory follows last valid in-game save, not arbitrary memory reads. The host must be reachable for active sessions; changed address may require editing. The existing LAN/private VPN transport is not internet-wide secure transport; do not expose raw HTTP to the public internet.

## Additional mandatory update acceptance gate
- An active host/guest lobby survives an application update or updater rollback. Only code is swapped; local lobby, membership, run token, graveyard, profile and seed journals are outside app/. Resume marker survives process exit. On launch rejoin the same ID and rebuild fresh live state; never reset the run. Block update during incomplete seed transactions or running file operations. A short transport interruption during process restart is expected.
- Runtime lifecycle adapter and program-swap/restart regression tests added; wire the actual updater and Tk startup to this adapter before release.

## UI integration candidate
- Main lobby list/host/join/resume/delete, live snapshot gate, seed participant and updater resume hooks wired into Tk. Version 5.0.0 and complete manifest exist only on development branch. Must verify full Windows regression suite and actual UI/real Azahar before release.
- Remaining: replace legacy simulator with persistent V5 simulator; harden state reconciliation, UI update smoke tests and offline deletion behavior; verify actual two-PC game/seed/update flow.

## Simulator integration
- The developer tab now uses a persistent synthetic V5 host and bot with separate local data roots. It supports both players' game lifecycles, evolution, KO, shared seed phases, simulated failures, restart and deletion. It cannot change a real ROM or save. The simulator also has an update resume marker.

## Final candidate checks
- Added test of actual Windows Tk construction and simulation/lobby navigation, offline deletion across hosted sessions, uncertain live sample invalidation, and changed-run reconnect. Display unknown badge counts instead of stale values. Real two-PC Azahar/ROM verification remains the final manual acceptance gate.

## Additional release review
- Re-submit unchanged local snapshots after the host invalidates a peer's live state. Discard samples from a replaced reader or a different run. Regression tests cover the missing-authoritative-snapshot case.
- V4.6.3's existing updater requires disconnecting its temporary lobby. V5 persistence applies to V5-created lobbies, not retroactively to a deleted V4 temporary session. The standalone ROM/save remain outside the program updater. Real ROM and two-PC manual acceptance are still required before promotion to main.

## Release decision
The owner explicitly approved publishing V5.0.0 to main for the two-player real-world acceptance test after automated verification. The existing stable backup remains untouched. Release notes document fresh Windows install, private network requirements, and limitations; real ROM and two-PC verification are pending, not claimed as passed.
