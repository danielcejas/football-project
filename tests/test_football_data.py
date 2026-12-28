import datetime

import pytest

from src.etl.clean_football_data import parse_matches
from src.scraping.football_data.client import season_url
from src.seasons import current_season, seasons_since_first

HEADER = "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,HxG,AxG,HS,AS\n"


def test_season_url_uses_two_digit_years():
    assert season_url("La_liga", "2026").endswith("/2627/SP1.csv")
    assert season_url("La_liga", "2099").endswith("/9900/SP1.csv")


def test_parse_match_maps_names_and_reads_day_first_dates():
    match = parse_matches(HEADER + "SP1,02/12/2026,20:00,Ath Bilbao,Betis,2,1,2.23,1.83,18,11\n")[0]
    assert match["match_date"] == datetime.date(2026, 12, 2)
    assert (match["home_team"], match["away_team"]) == ("Athletic Club", "Real Betis")
    assert (match["home_goals"], match["away_goals"], match["home_xg"]) == (2, 1, 2.23)


def test_missing_stats_are_none_not_zero():
    match = parse_matches("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,HS\nSP1,02/12/2023,Betis,Celta,0,0,\n")[0]
    assert match["home_goals"] == 0
    assert match["home_xg"] is None
    assert match["home_shots"] is None


def test_blank_and_unplayed_rows_are_skipped():
    assert parse_matches(HEADER + ",,,,,,,,,,\nSP1,02/12/2026,20:00,Betis,Celta,,,,,,\n") == []


def test_unknown_team_fails_instead_of_creating_a_duplicate():
    with pytest.raises(ValueError, match="Eibar"):
        parse_matches(HEADER + "SP1,02/12/2026,20:00,Eibar,Betis,1,0,1,1,1,1\n")


def test_season_changes_in_july():
    assert current_season(datetime.date(2026, 6, 30)) == "2025"
    assert current_season(datetime.date(2026, 7, 1)) == "2026"
    assert seasons_since_first(datetime.date(2026, 12, 28)) == ["2023", "2024", "2025", "2026"]
