import pandas as pd
import pytest

from src.analytics.roles import assign_roles, match_role


@pytest.mark.parametrize(
    "slot, formation, expected",
    [
        (11, "4-3-3", "GK"), (35, "4-3-3", "CB"), (32, "4-4-2", "FB"), (62, "3-5-2", "FB"),
        (71, "4-4-2", "W"), (71, "3-4-3", "FB"), (79, "5-4-1", "W"), (75, "4-3-3", "CM"),
        (83, "4-2-3-1", "W"), (85, "4-2-3-1", "AM"), (84, "3-4-2-1", "AM"), (107, "4-3-3", "W"),
        (105, "4-3-3", "ST"), (None, "4-3-3", None), (float("nan"), None, None),
    ],
)
def test_match_role(slot, formation, expected):
    assert match_role(slot, formation) == expected


def _roles(*matches):
    df = pd.DataFrame(matches, columns=["lineup_slot", "minutes"])
    return assign_roles(df.assign(player_id=1, season="2026", formation="4-3-3")).tolist()


def test_second_position_needs_a_third_of_the_minutes():
    assert _roles((35, 90), (35, 90), (32, 90)) == ["CB", "CB", "FB"]
    assert _roles((35, 90), (35, 90), (35, 90), (32, 90)) == ["CB"] * 4


def test_substitute_minutes_go_to_the_main_position():
    assert _roles((35, 90), (None, 20)) == ["CB", "CB"]
    # y cuentan en el total: 90 de 290 no llega a un tercio
    assert _roles((35, 180), (32, 90), (None, 20)) == ["CB"] * 3


def test_player_who_never_starts_has_no_position():
    assert _roles((None, 30), (None, 20)) == [None, None]


def test_seasons_are_independent():
    df = pd.DataFrame({
        "player_id": 1, "season": ["2025", "2026"], "minutes": 90, "lineup_slot": [35, 105], "formation": "4-3-3",
    })
    assert assign_roles(df).tolist() == ["CB", "ST"]
