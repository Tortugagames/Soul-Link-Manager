"""Specification of the intended native ROM hard cap; not a runtime patch.

The future ARM implementation must obtain both the earned badge flags and
experience threshold from the local game. This reference does not access
game memory, a manager, a lobby or the network.
"""

CAPS = (12, 25, 32, 34, 37, 42, 48, 59, 65, 68)


def cap_for_progress(badge_mask: int, *, elite_four_defeated=False, champion_defeated=False) -> int:
    if type(badge_mask) is not int or not 0 <= badge_mask <= 0xFF:
        raise ValueError('Badge mask must be an unsigned byte')
    count = badge_mask.bit_count()
    if count < 8:
        return CAPS[count]
    if champion_defeated:
        return 100
    return CAPS[9 if elite_four_defeated else 8]


def clamp_experience_gain(current_exp: int, earned_exp: int, cap_exp: int) -> int:
    """Return only the portion of a grant that can be stored in this Pokémon.

    cap_exp is supplied by the game's own species/form growth-curve logic:
    it is the minimum cumulative XP needed to attain the cap level.
    Excess XP is discarded before addition, never deferred to a later badge.
    An already over-levelled encounter is not silently delevelled.
    """
    for value in (current_exp, earned_exp, cap_exp):
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            raise ValueError('XP must be an unsigned 32-bit integer')
    if current_exp >= cap_exp:
        return 0
    return min(earned_exp, cap_exp - current_exp)
