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

## First isolated native experiment (2026-12-21)

The local battle trace identified the entry to the per-Pokémon XP grant path.
The new experimental hook clamps the remaining grant to the XP required for
the current badge cap, using the game's existing growth-curve routines.
It clears the remaining grant at/above the cap and leaves older total XP
untouched. Its main-code trampoline uses a module-relative return address so
CRO relocation does not change it. The hook is built from original ARM
instructions; no game code or ROM is included in this repository.

The native experiment accepts only the exact main-code and CRO SHA256 values
observed in the supplied test-seed diagnostics. It inserts the stub in the
verified main text page padding, reconstructs ExeFS with uncompressed code,
moves RomFS as a whole, patches the original CRO entry, and recalculates
affected hashes. It refuses to overwrite an existing destination, and on
failure removes only the incomplete new output. It does not read or modify
save or lobby paths. Neither manager nor Cloudflare is involved.

The byte at the candidate badge address matched four badges in the supplied
trace, but must be verified across fresh launches, different seeds and
progression before production. This experiment covers combat XP only and uses
cap 65 at eight badges. Elite Four/Champion unlocks, candies and daycare
are still pending. ROM loading and in-game behavior have not been tested on
Azahar. The independent small A32 interpreter and synthetic NCCH tests do
not replace real-game verification. Use only a separate copy of the user's
seed and a separate emulator profile with a copied save; do not use save
states from the unmodified ROM. Stable main and all lobby code remain unchanged.

### Test-tool compatibility hotfix

The first local attempt stopped on the input NCCH's stale content size before
creating any copy. UPR-ZX `NCCH.saveAsNCCH` updates the ExeFS and RomFS
offsets/sizes and their superblock hashes but leaves the copied header content
size at 0x104 unchanged. The v2 test tool now derives the input's logical end
from the independently checked RomFS bounds, preserves any physical file tail,
and writes the corrected content size for the new copy. Exact executable
fingerprints, original hash checks, exheader validation and exclusive
destination remain mandatory. Three additional test cases cover stale header
sizes, physical tails, and refusal of wrong exheader sizes. The previous tool
is superseded by `checks/levelcap_test_patch_v2.py`.
