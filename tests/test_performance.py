import pandas as pd
import pytest

from src.analytics.compute_performance import SUM_COLS, aggregate
from src.analytics.performance import PROFILES, penalty_adjusted_goals, rate_players

BASE = {
    **dict.fromkeys(SUM_COLS, 0.0), "duels_won": 50, "duels_lost": 50, "passes_completed": 800,
    "passes_attempted": 1000, "long_balls_completed": 50, "long_balls_attempted": 100,
    "final_third_passes": 50, "team_final_third_passes": 1000,
}


def _player(player_id, position="ST", minutes=1800, season="2026", **stats):
    row = {
        "player_id": player_id, "season": season, "position": position, "minutes": minutes,
        "total_minutes": minutes, "opponent_possession_minutes": minutes,
    }
    return {**row, **BASE, **stats}


def _rate(*players):
    return rate_players(pd.DataFrame(players)).set_index("player_id")


def _ratings(*players):
    return _rate(*players)["rating"]


def test_every_profile_adds_up_to_100():
    for profiles in PROFILES.values():
        for weights in profiles.values():
            assert sum(weights.values()) == 100


def test_better_production_gets_a_higher_rating():
    r = _ratings(_player(1, npxg=12, goals=12), _player(2, npxg=5, goals=5), _player(3, npxg=1, goals=1))
    assert r[1] > r[2] > r[3]
    assert r.between(0, 100).all()


def test_scoring_counts_more_than_expected_goals():
    r = _ratings(_player(1, goals=12, npxg=6), _player(2, goals=6, npxg=12))
    assert r[1] > r[2]


def test_players_are_only_compared_with_their_position():
    r = _ratings(
        _player(1, npxg=12), _player(2, npxg=5),
        _player(3, "CB", duels_won=80, duels_lost=20), _player(4, "CB", duels_won=30, duels_lost=70),
    )
    assert r[3] == r[1]
    assert r[4] == r[2]


def test_wingers_and_attacking_midfielders_share_one_group():
    r = _ratings(_player(1, "W", goals=9), _player(2, "AM", goals=6), _player(3, "AM", goals=3), _player(4, "W"))
    assert list(r.sort_values(ascending=False).index) == [1, 2, 3, 4]
    assert r.nunique() == 4


def test_same_rate_in_fewer_minutes_counts_less():
    r = _ratings(
        _player(1, minutes=2700, npxg=15), _player(2, minutes=540, npxg=3),
        _player(3, npxg=1), _player(4, npxg=1),
    )
    assert r[1] > r[2] > r[3]


def test_goalkeepers_few_minutes_and_unknown_positions_are_left_out():
    r = _ratings(_player(1), _player(2, "GK"), _player(3, minutes=449), _player(4, position=None))
    assert list(r.index) == [1]


def test_midfielders_get_the_profile_that_suits_them():
    r = _rate(
        _player(1, "CM", key_passes=60, assists=8, final_third_passes=200, duels_won=40, duels_lost=60),
        _player(2, "CM", tackles=70, interceptions=50, recoveries=150, duels_won=65, duels_lost=35),
        _player(3, "CM", tackles=20, interceptions=10, recoveries=50),
        _player(4, "CM", key_passes=10, assists=1),
    )
    assert r.loc[1, "profile"] == "Organizador"
    assert r.loc[2, "profile"] == "Pivote"
    assert r.loc[[1, 2], "rating"].min() > r.loc[[3, 4], "rating"].max()


def test_similar_in_both_profiles_is_labelled_complete():
    r = _rate(_player(1, "CB", interceptions=40, duels_won=70, duels_lost=30), _player(2, "CB"))
    assert r["profile"].tolist() == ["Completo", "Completo"]


def test_being_dribbled_past_lowers_a_defender():
    r = _ratings(_player(1, "FB", dribbled_past=5), _player(2, "FB", dribbled_past=30))
    assert r[1] > r[2]


def test_possession_is_corrected_for_center_backs_only():
    def pair(position):
        # el 1 roba algo menos, pero su rival casi no tiene el balón
        return _ratings(
            _player(1, position, interceptions=18, opponent_possession_minutes=1150),
            _player(2, position, interceptions=20, opponent_possession_minutes=1800),
        )

    center_backs, full_backs = pair("CB"), pair("FB")
    assert center_backs[1] > center_backs[2]
    assert full_backs[1] < full_backs[2]


def test_overall_rating_is_the_minutes_weighted_mean():
    r = rate_players(pd.DataFrame([
        {**_player(1, "FB", minutes=1200, tackles=60), "total_minutes": 1600},
        {**_player(1, "CB", minutes=400), "total_minutes": 1600},
        _player(2, "FB", tackles=10), _player(3, "CB", interceptions=40),
    ]))
    mine = r[r["player_id"] == 1].set_index("position")
    expected = (mine["rating"]["FB"] * 1200 + mine["rating"]["CB"] * 400) / 1600
    assert len(mine) == 2
    assert mine["rating"]["FB"] != mine["rating"]["CB"]
    assert mine["overall_rating"].tolist() == pytest.approx([expected, expected])


def test_penalties_count_half_and_misses_cost():
    # dos goles y uno de penalti; un penalti fallado; dos penaltis, uno dentro y otro fuera
    goals = penalty_adjusted_goals(
        pd.Series([2, 0, 1]), pd.Series([1.29, 0.79, 1.58]), pd.Series([0.5, 0.0, 0.0]), pd.Series([0, 1, 1])
    )
    assert goals.tolist() == [1.5, -0.75, -0.25]


def _match(slot, minutes, **stats):
    return {
        "player_id": 1, "team_id": 7, "season": "2026", "minutes": minutes, "lineup_slot": slot,
        "formation": "4-3-3", "xg": 0.0, "penalties_missed": 0, "team_attack": 2.0,
        "team_final_third": 60.0, "possession": 60.0, **dict.fromkeys(SUM_COLS, 0.0), **stats,
    }


def test_aggregate_splits_positions_and_adds_leftovers_to_the_main_one():
    df = aggregate(pd.DataFrame([
        *[_match(34, 90, tackles=1)] * 5, *[_match(32, 90, tackles=3)] * 4,
        _match(75, 90, tackles=5), _match(None, 30, tackles=2),
    ])).set_index("position")
    assert df["minutes"].to_dict() == {"CB": 570, "FB": 360}
    assert df["tackles"].to_dict() == {"CB": 12, "FB": 12}
    assert set(df["total_minutes"]) == {930}
    assert df.loc["FB", "opponent_possession_minutes"] == pytest.approx(360 * 40 / 50)


def test_attack_share_uses_the_minutes_played():
    df = aggregate(pd.DataFrame([_match(105, 45, npxg=0.3, xa=0.2)]))
    assert df["attack_share"].tolist() == pytest.approx([50.0])


def test_empty_input():
    assert rate_players(pd.DataFrame([_player(1, minutes=10)])).empty
