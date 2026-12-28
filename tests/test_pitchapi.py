import pytest

from src.etl.clean_pitchapi import parse_match, parse_team_match, starter_position

MATCH = {
    "id": "m_1",
    "date": "2026-12-21",
    "home_team": {"id": "t_1", "name": "Athletic Club"},
    "away_team": {"id": "t_2", "name": "Deportivo Alavés"},
}
LINEUPS = {
    "home": {"formation": "4-3-3", "starters": [{"player_id": "p_1", "position_id": 105}], "subs": []},
    "away": {"starters": [], "subs": [{"player_id": "p_2", "position_id": 1}]},
}


def _player(player_id, team_id, **stats):
    group = {key: {"key": key, "stat": {"value": value}} for key, value in stats.items()}
    return {"player": {"id": player_id, "name": player_id}, "team_id": team_id, "stats": [{"stats": group}]}


def _parse(*players):
    return parse_match(MATCH, list(players), LINEUPS, "La_liga", "2026")


def test_parse_maps_team_position_and_stats():
    starter, substitute = _parse(
        _player("p_1", "t_1", minutes_played=90, goals=1, total_shots=3, expected_goals=0.4),
        _player("p_2", "t_2", minutes_played=12, tackles=2),
    )
    assert (starter["team"], starter["position"], starter["goals"], starter["xg"]) == ("Athletic Club", "F", 1, 0.4)
    assert (substitute["team"], substitute["position"]) == ("Alaves", "D")
    assert (starter["lineup_slot"], substitute["lineup_slot"]) == (105, None)
    assert starter["formation"] == "4-3-3"


def test_omitted_attacking_stats_are_zero_but_omitted_saves_are_unknown():
    row = _parse(_player("p_1", "t_1", minutes_played=90))[0]
    assert (row["shots"], row["xg"], row["xa"]) == (0, 0, 0)
    assert row["saves"] is None


def test_goalkeeper_passes_keep_completed_and_attempted():
    player = _player("p_1", "t_1", minutes_played=90, keeper_sweeper=2, accurate_passes=20)
    player["stats"][0]["stats"]["accurate_passes"]["stat"]["total"] = 25
    row = _parse(player)[0]
    assert (row["sweeper_actions"], row["passes_completed"], row["passes_attempted"]) == (2, 20, 25)
    assert row["high_claims"] is None


def test_players_without_minutes_are_skipped():
    assert _parse(_player("p_1", "t_1", minutes_played=0), _player("p_2", "t_2")) == []


def test_parse_team_match():
    side = {
        "team": {"id": "t_2"},
        "defending": {"ppda": 9.5},
        "territory": {"possession_pct": 40.0, "field_tilt": None, "box_entries": 12},
        "tempo": {"direct_speed": 1.8},
    }
    row = parse_team_match(MATCH, {"teams": [side]}, "La_liga", "2026")[0]
    assert (row["team"], row["home_team"], row["ppda"], row["field_tilt"]) == ("Alaves", "Athletic Club", 9.5, None)


@pytest.mark.parametrize(
    "position_id, expected", [(11, "GK"), (35, "D"), (76, "M"), (83, "F"), (85, "M"), (105, "F"), (-1, None), (None, None)]
)
def test_starter_position(position_id, expected):
    assert starter_position(position_id) == expected
