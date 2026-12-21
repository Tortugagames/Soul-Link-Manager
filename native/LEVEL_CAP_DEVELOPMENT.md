# V5.1.5 – ROM hard level cap (research branch, not a release)

Requested behavior: each randomized Pokémon Y ROM independently enforces the next
gym's level cap from its own game's progress. No RPC, manager, lobby, internet
or Cloudflare dependency for enforcement. The existing V5.1.4 release, update
manifest, lobby code, storage format, game profiles, seed/reset code and
Cloudflare worker are deliberately unchanged on this research branch.

## Specification

- Caps: 12, 25, 32, 34, 37, 42, 48, 59, 65 (Elite Four), 68 (Champion).
- At an XP grant, use the game's growth-curve function for the minimum
  cumulative XP for the current cap. Grant no more than the remaining XP to
  that threshold. Discard excess immediately, including when already capped.
- After each **local** badge, XP restarts naturally from the existing total.
  No accumulated deferred XP and no change to the user's total earned XP.
- Verify individual awards, EXP Share, capture XP, multiple awards per battle,
  Rare Candy level-up checks, and daycare before calling the patch complete.
- If a capture/gift is already above cap, do not silently reduce its level.
  The intended post-Champion cap is 100; verify the local champion flag.
- A seed patch must be variant-aware and verified before seed installation.
  No mutation of the original ROM; any failed or mismatched patch aborts
  before the generated ROM and save are installed. Never touch old lobby
  storage. Do not mix the game's internal progress with shared lobby badges.

## Current stage

The reference implementation covers only the proposed arithmetic/progress
policy. It is not executed by either the manager or the game.

The diagnostic in `checks/levelcap_probe.py` queries local Azahar RPC v2, selects
only title 0004000000055E00, reads a bounded program-code window and two
unverified badge candidates, and emits a small standalone report. No input
injection, writes to RAM, ROM, save or lobby, or relay/network traffic outside
the loopback interface. The probe does not establish a correct hook by itself.

Sources for the probe's starting points:
- Azahar RPC protocol: https://github.com/Azahar-emu/azahar/blob/master/src/core/rpc/packet.h and rpc_server.cpp.
- Public XY 1.5 EXP multiplier hook by ymyn:
  https://gbatemp.net/threads/gateway-cheats.402900/page-218 (post 4351).
- Experimental badge candidate addresses use the reported XY 1.0 money
  addresses plus the four-byte distance documented in PKHeX Misc6XY:
  https://github.com/kwsch/PKHeX/blob/master/PKHeX.Core/Saves/Substructures/Gen6/Misc6XY.cs
  and https://gbatemp.net/threads/pokemon-x-y-actionreplay-codes-1-0.654904/.
  A matching count by itself does not verify the address.

## Release gate

1. Collect diagnostic output from the actual game revision and independently
   verify the native XP award, badge and other progression functions.
2. Build an original ARM hook that consults local game progress and clamps
   XP before it is granted (not a subsequent manager/cheat correction).
3. Apply the patch locally to a scratch randomized output, verify original
   instructions, checksums/layout and compatibility with the game's growth
   curves and randomizer modifications. Do not distribute any game files.
4. Test in Azahar with a separate throwaway game profile: gain to cap via
   battle and EXP Share, no overflow for repeated fights, gain after badge,
   candy/daycare behavior, save/reload, speed-up, and two independent runs.
5. Test rollback and old lobby data retention; only then bump version and
   publish a regular manager update.

The first diagnostic is read-only and can be run on an existing game.
No actual ROM patch is included in this branch yet.
