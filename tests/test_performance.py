import pandas as pd

from src.analytics.performance import COUNT_COLS, defender_group, rate_players


def _player(player_id, position="F", minutes=1800, season="2026", **stats):
    row = {col: 0.0 for col in COUNT_COLS}
    row.update(duels_won=50, duels_lost=50, saves=0)
    row.update(stats)
    return {"player_id": player_id, "season": season, "position": position, "minutes": minutes, **row}


def _ratings(*players):
    return rate_players(pd.DataFrame(players)).set_index("player_id")["rating"]


def test_better_production_gets_a_higher_rating():
    r = _ratings(_player(1, npxg=12, goals=12), _player(2, npxg=5, goals=5), _player(3, npxg=1, goals=1))
    assert r[1] > r[2] > r[3]
    assert r.between(0, 100).all()


def test_players_are_only_compared_with_their_position():
    r = _ratings(
        _player(1, npxg=12), _player(2, npxg=5),
        _player(3, "CB", duels_won=80, duels_lost=20), _player(4, "CB", duels_won=30, duels_lost=70),
    )
    assert r[3] == r[1]
    assert r[4] == r[2]


def test_same_rate_in_fewer_minutes_counts_less():
    r = _ratings(
        _player(1, minutes=2700, npxg=15), _player(2, minutes=540, npxg=3),
        _player(3, npxg=1), _player(4, npxg=1),
    )
    assert r[1] > r[2] > r[3]


def test_conceding_less_is_better_for_goalkeepers():
    r = _ratings(
        _player(1, "GK", saves=60, goals_conceded=15, goals_prevented=5),
        _player(2, "GK", saves=60, goals_conceded=30, goals_prevented=-5),
    )
    assert r[1] > r[2]


def test_few_minutes_or_unknown_position_are_left_out():
    r = _ratings(_player(1), _player(2, minutes=449), _player(3, position=None))
    assert list(r.index) == [1]


def test_defender_group_follows_most_common_starting_role():
    assert defender_group(18, 20) == "CB"
    assert defender_group(2, 20) == "FB"
    assert defender_group(5, 10) == "CB"
    assert defender_group(0, 0) is None


def test_creative_full_back_is_not_punished_for_few_clearances():
    r = _ratings(
        _player(1, "FB", xa=8, key_passes=50, clearances=20), _player(2, "FB", xa=1, clearances=20),
        _player(3, "CB", clearances=150), _player(4, "CB", clearances=60),
    )
    assert r[1] > r[2]
    assert r[1] == r[3]


def test_empty_input():
    assert rate_players(pd.DataFrame([_player(1, minutes=10)])).empty
