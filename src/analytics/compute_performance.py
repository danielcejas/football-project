"""Calcula la nota de rendimiento por posición y la guarda en marts.player_performance.

Uso: python -m src.analytics.compute_performance [competition]
"""

import sys

import pandas as pd
from sqlalchemy import text

from src.analytics.performance import rate_players
from src.db.connection import get_engine


def load_features(competition: str) -> pd.DataFrame:
    query = """
        SELECT p.id AS player_id, s.season, p.position,
               (array_agg(t.id ORDER BY s.match_date DESC))[1] AS team_id,
               SUM(s.minutes) AS minutes,
               SUM(s.goals) AS goals, SUM(s.assists) AS assists,
               SUM(s.npxg)::float AS npxg, SUM(s.xa)::float AS xa,
               SUM(s.key_passes) AS key_passes, SUM(s.tackles) AS tackles,
               SUM(s.interceptions) AS interceptions, SUM(s.clearances) AS clearances,
               SUM(s.shot_blocks) AS shot_blocks, SUM(s.recoveries) AS recoveries,
               SUM(s.duels_won) AS duels_won, SUM(s.duels_lost) AS duels_lost,
               SUM(s.saves) AS saves, SUM(s.goals_conceded) AS goals_conceded,
               SUM(s.goals_prevented)::float AS goals_prevented
        FROM staging.pitchapi_player_matches s
        JOIN core.players p ON p.pitchapi_player_id = s.pitchapi_player_id
        JOIN core.teams t ON t.canonical_name = s.team
        WHERE s.competition = :competition
        GROUP BY p.id, s.season, p.position
    """
    return pd.read_sql(text(query), get_engine(), params={"competition": competition})


def run(competition: str = "La_liga") -> None:
    df = rate_players(load_features(competition))
    rows = df[["player_id", "season", "team_id", "position", "minutes", "rating"]].assign(
        competition=competition
    ).to_dict(orient="records")
    with get_engine().begin() as conn:
        conn.execute(
            text("DELETE FROM marts.player_performance WHERE competition = :competition"),
            {"competition": competition},
        )
        if rows:
            conn.execute(
                text(
                    """
                    INSERT INTO marts.player_performance
                        (player_id, competition, season, team_id, position, minutes, rating)
                    VALUES (:player_id, :competition, :season, :team_id, :position, :minutes, :rating)
                    """
                ),
                rows,
            )
    print(f"marts.player_performance actualizado: {len(rows)} filas")


if __name__ == "__main__":
    run(*sys.argv[1:2])
