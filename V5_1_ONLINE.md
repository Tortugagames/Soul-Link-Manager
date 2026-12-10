# V5.1 – Online Multiplayer (development)

## Design
- HTTPS relay through Cloudflare Workers Free / SQLite-backed Durable Objects; no paid services or API subscriptions. No port forward, VPN, external player application or Python dependency. Online encryption uses the built-in Windows CNG API.
- This is a relayed connection, not direct P2P. Payloads are end-to-end encrypted with Windows CNG AES-256-GCM, using an independent key derived from the high-entropy private invitation. HTTPS is also mandatory. The relay sees room identifiers, timing, sizes and transport credentials, not the inner lobby payload. No ROM/save upload. Only encrypted messages for the existing lobby protocol pass through the relay.
- Relay persists credential digests and, after host deletion, an encrypted permanent tombstone, not game state. Host remains authoritative, local lobby membership/run files are unchanged. Room routing uses an unguessable lobby ID and distinct host/guest capabilities. Invite codes are private and contain a relay address and invitation capability.
- The provider has a 100,000 request/day free limit and 13,000 GB-s/day Durable Object duration limit; keep the account on Free. Operations fail at quota rather than incur charges. Availability and free quotas are not guaranteed forever. No automatic paid fallback.
- Deployment is not yet performed; repository code alone does not create an internet endpoint.

## One-time deployment (owner only)

Browser-only option: Cloudflare Dashboard → Workers & Pages → Create application → import existing GitHub repository Tortugagames/Soul-Link-Manager. Choose production branch develop/v5.1-online, root directory /, Worker name soul-link-relay, empty build command, deploy command npx wrangler deploy --config relay/wrangler.toml. Choose Workers Free only and disable unnecessary preview builds. Check the generated workers.dev address and /health. No Node installation needed on the player PCs.

CLI alternative:
1. Create a Cloudflare account on the **Workers Free** plan. Do not select paid plans or enable paid services.
2. In the repository's relay/ folder, use Node/npm and run npx wrangler deploy, authenticate in the browser, and choose a free workers.dev subdomain. No custom domain needed. This is a developer-only deployment step, not required on player PCs.
3. Check https://<worker>.<subdomain>.workers.dev/health returns the service marker.
4. Configure the deployed HTTPS origin in the manager. Do not share Cloudflare credentials or tokens. The friend uses the generated invitation code only.

## Gates
- Runtime and UI integrated: online invitation, persistent mode, existing-lobby conversion, LAN fallback, and reconnect. Verify with tests before release.
- Add Windows integration tests, transport errors, host reconnect, update compatibility, relay isolation and quota/backoff tests.
- Validate deployed relay with two internet connections before release. Main remains V5.0.0 until then.

## Test candidate
- Windows native AES-GCM known-answer vector, ciphertext tampering, two-player encrypted relay mock, persisted code/reconnect, no LAN exposure on failed setup, replay, Node relay routing/credential persistence, actual V4.6.3 and V5.0.0 updater migration checks added. CI results must be verified; no real public endpoint tested yet.

- Online deletion notices survive an offline guest and relay outage; the host retains a local retry journal until the encrypted tombstone is acknowledged. Old relay origins are retained for deletion notices even if a lobby switches back to LAN.

## Mandatory release checklist after Cloudflare is connected to main
Every release, including UI-only changes and bug fixes, must verify Windows regression tests, persistent lobby/save compatibility, updater manifest and the Cloudflare production deployment of the released commit. Check the public /health endpoint and perform online host/join, synchronization, reconnect and deletion smoke tests with isolated test data. Report actual results and any unavailable checks; do not mark the release fully verified if a check is outstanding. Keep Workers Free and no paid fallback. After the initial online acceptance test and V5.1 promotion, switch the production branch to main and keep builds enabled.

## Public relay deployment
Owner reports successful deployment at https://soul-link-relay.emulatoruser1337.workers.dev. This origin is the default for fresh installations, with optional local override. A separate Windows CI job exercises real HTTPS with disposable synthetic data, including encrypted join, snapshots, persistence, reconnect, and deletion. It does not open Azahar or any actual game files. The deployed service remains on the development branch until release and branch switch.

## Production setup confirmed
The owner confirmed that Cloudflare production is now connected to main with a successful build. V5.1.0 was promoted to main after 186 passing Windows tests and the successful real public HTTPS smoke test (run 48403917508). The release workflow now runs on main too: it requires the Cloudflare check for the exact production commit before the public relay smoke test. Missing/failed deployment checks fail closed. Keep all Cloudflare builds enabled, including documentation-only releases. Real two-PC Azahar testing remains manual.

## V5.1.1 certificate hotfix
Windows Python OpenSSL rejected the relay certificate on a player's Windows 10 PC, while Schannel and the player's truststore test succeeded. The relay now uses a bundled MIT-licensed Windows-only truststore v0.10.5 implementation (no pip required, no global TLS patch, no insecure fallback). Wire protocol, invite format, Cloudflare Worker and persisted game/lobby data remain unchanged. The production smoke test uses the same opener. Actual Windows 10 peer join still needs manual confirmation.

## V5.1.2 updater certificate hotfix
The same Windows-native TLS validation now applies to GitHub API and raw update downloads, preserving SHA-256, pinned commits and the current proxy behavior. The update helper imports TLS lazily and requires no extra package. Existing affected installations with a broken updater must bootstrap once: close Manager and emulator, download the official ZIP in a working browser, extract it, and replace only the Python program files in the original app directory (keep personal data and all other directories). Alternatively start the extracted official ZIP under the same Windows account if local paths are absolute; in-place repair is preferred. No relay protocol or data schema change. Production CI verifies actual GitHub downloads in addition to relay tests.

## V5.1.3 lobby death statistics
The Stats tab keeps the existing per-player tally, now with lifetime lobby totals and a separate current-run count. Three compact cumulative counters (host, guest, unattributed) are carried into the next run only on a successful two-party seed commit; the active run is counted live, not twice. Existing lobbies retain all current-run data; earlier discarded runs cannot be reconstructed, so the UI states the earliest covered run when greater than one. No changes to network transport, server, invitations, game reading, ROMs or save handling. Death history is per lobby, not shared across lobbies. Older host versions do not accumulate the new counters; both players should update before starting the next run.

## V5.1.4 team overview
Two side-by-side player panels, each with a 2-by-3 party grid, live HP/level, and optional held-item name/sprite. PK6 held item is the little-endian uint16 at offset 0x0A (PKHeX PK6); already read in the existing party data range. Generation-6 item mapping from PokéAPI (pinned source and license in live.py); missing/unknown IDs or missing sprites have text fallbacks. Optional held_item metadata does not change the transport or protocol and is safe with old snapshots. Both players should update for items to propagate. The existing actual-team detection permits transient 5/4 (and 6/4) after catches; UI highlights the over-limit count and no automatic moves/deletions are made. Box changes are recognized from the saved inventory. Manual team-limit enforcement remains as before. No modifications to Cloudflare code, TLS policy, save handling, lobby storage or seed logic.
