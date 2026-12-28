"""Lleva staging.football_data_matches a core.teams y core.matches."""

from sqlalchemy import text

from src.db.connection import get_engine


def run(competition: str, season: str) -> None:
    params = {"competition": competition, "season": season}
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO core.teams (canonical_name)
                SELECT home_team FROM staging.football_data_matches
                WHERE competition = :competition AND season = :season
                UNION
                SELECT away_team FROM staging.football_data_matches
                WHERE competition = :competition AND season = :season
                ON CONFLICT (canonical_name) DO NOTHING
                """
            ),
            params,
        )
        # Si el partido ya vino de Understat se respeta su fecha: build_team_match_stats
        # cruza las estadísticas de equipo de Understat por fecha.
        result = conn.execute(
            text(
                """
                INSERT INTO core.matches (
                    match_date, competition, season, home_team_id, away_team_id,
                    home_score, away_score
                )
                SELECT fd.match_date, fd.competition, fd.season, ht.id, at.id,
                       fd.home_goals, fd.away_goals
                FROM staging.football_data_matches fd
                JOIN core.teams ht ON ht.canonical_name = fd.home_team
                JOIN core.teams at ON at.canonical_name = fd.away_team
                WHERE fd.competition = :competition AND fd.season = :season
                ON CONFLICT (competition, season, home_team_id, away_team_id) DO UPDATE SET
                    match_date = CASE WHEN core.matches.understat_match_id IS NULL
                                      THEN EXCLUDED.match_date
                                      ELSE core.matches.match_date END,
                    home_score = EXCLUDED.home_score,
                    away_score = EXCLUDED.away_score
                """
            ),
            params,
        )
    print(f"core.matches {season}: {result.rowcount} partidos")
