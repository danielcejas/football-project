"""Calcula la nota de rendimiento por posición y la guarda en marts.player_performance.

Uso: python -m src.analytics.compute_performance [competition]
"""

import sys

import pandas as pd
from sqlalchemy import text

from src.analytics.performance import defender_group, rate_players
from src.db.connection import get_engine

# Huecos de los centrales en la formación, con línea de cuatro (34, 36) o de tres (33, 35, 37).
CENTER_BACK_SLOTS = [33, 34, 35, 36, 37]


def load_features(competition: str) -> pd.DataFrame:
    # attack_share: el ataque del equipo se reparte según los minutos que jugó en cada partido.
    query = """
        WITH stats AS (
            SELECT *, SUM(npxg + xa) OVER (PARTITION BY pitchapi_match_id, team) AS team_attack
            FROM staging.pitchapi_player_matches
        )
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
               SUM(s.goals_prevented)::float AS goals_prevented,
               (100 * SUM(s.npxg + s.xa)
                   / NULLIF(SUM(s.team_attack * s.minutes / 90.0), 0))::float AS attack_share,
               COUNT(s.lineup_slot) AS starts,
               COUNT(*) FILTER (WHERE s.lineup_slot = ANY(:center_back_slots)) AS center_back_starts
        FROM stats s
        JOIN core.players p ON p.pitchapi_player_id = s.pitchapi_player_id
        JOIN core.teams t ON t.canonical_name = s.team
        WHERE s.competition = :competition
        GROUP BY p.id, s.season, p.position
    """
    params = {"competition": competition, "center_back_slots": CENTER_BACK_SLOTS}
    df = pd.read_sql(text(query), get_engine(), params=params)
    defenders = df["position"] == "D"
    df.loc[defenders, "position"] = [
        defender_group(center_back, starts)
        for center_back, starts in zip(
            df.loc[defenders, "center_back_starts"], df.loc[defenders, "starts"]
        )
    ]
    return df


def run(competition: str = "La_liga") -> None:
    df = rate_players(load_features(competition))
    rows = df[["player_id", "season", "team_id", "position", "minutes", "rating", "attack_share"]].assign(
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
                        (player_id, competition, season, team_id, position, minutes, rating,
                         attack_share)
                    VALUES (:player_id, :competition, :season, :team_id, :position, :minutes, :rating,
                            :attack_share)
                    """
                ),
                rows,
            )
    print(f"marts.player_performance actualizado: {len(rows)} filas")


if __name__ == "__main__":
    run(*sys.argv[1:2])
