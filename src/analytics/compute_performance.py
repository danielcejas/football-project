"""Calcula la nota de rendimiento por puesto y la guarda en marts.player_performance.

Uso: python -m src.analytics.compute_performance [competition]
"""

import sys

import pandas as pd
from sqlalchemy import text

from src.analytics.performance import COUNT_COLS, penalty_adjusted_goals, rate_players
from src.analytics.roles import assign_roles
from src.db.connection import get_engine

SUM_COLS = [
    *COUNT_COLS, "duels_won", "duels_lost", "passes_completed", "passes_attempted",
    "long_balls_completed", "long_balls_attempted", "final_third_passes",
]


def load_matches(competition: str) -> pd.DataFrame:
    """Una fila por jugador de campo y partido."""
    query = f"""
        WITH stats AS (
            SELECT *,
                   SUM(npxg + xa) OVER team_match AS team_attack,
                   SUM(final_third_passes) FILTER (WHERE position IS DISTINCT FROM 'GK')
                       OVER team_match AS team_final_third
            FROM staging.pitchapi_player_matches
            WINDOW team_match AS (PARTITION BY pitchapi_match_id, team)
        )
        SELECT p.id AS player_id, t.id AS team_id, s.season, s.minutes, s.lineup_slot, s.formation,
               s.xg::float AS xg, COALESCE(s.penalties_missed, 0) AS penalties_missed,
               s.team_attack::float AS team_attack, s.team_final_third::float AS team_final_third,
               tm.possession::float AS possession,
               {", ".join(f"COALESCE(s.{c}, 0)::float AS {c}" for c in SUM_COLS)}
        FROM stats s
        JOIN core.players p ON p.pitchapi_player_id = s.pitchapi_player_id
        JOIN core.teams t ON t.canonical_name = s.team
        LEFT JOIN staging.pitchapi_team_matches tm
            ON tm.pitchapi_match_id = s.pitchapi_match_id AND tm.team = s.team
        WHERE s.competition = :competition AND s.position IS DISTINCT FROM 'GK'
        ORDER BY s.match_date
    """
    return pd.read_sql(text(query), get_engine(), params={"competition": competition})


def aggregate(matches: pd.DataFrame) -> pd.DataFrame:
    """Una fila por jugador, temporada y puesto, como la espera rate_players."""
    df = matches.copy()
    df["position"] = assign_roles(df)
    df["goals"] = penalty_adjusted_goals(df["goals"], df["xg"], df["npxg"], df["penalties_missed"])
    # Lo del equipo se reparte según los minutos que jugó en cada partido.
    df["team_final_third_passes"] = df["team_final_third"] * df["minutes"] / 90
    df["team_attack"] = df["team_attack"] * df["minutes"] / 90
    df["opponent_possession_minutes"] = df["minutes"] * (100 - df["possession"].fillna(50)) / 50
    df["total_minutes"] = df.groupby(["player_id", "season"])["minutes"].transform("sum")

    totals = {
        c: (c, "sum")
        for c in [*SUM_COLS, "minutes", "team_final_third_passes", "team_attack", "opponent_possession_minutes"]
    }
    result = df.groupby(["player_id", "season", "position"], as_index=False).agg(
        team_id=("team_id", "last"), total_minutes=("total_minutes", "first"), **totals
    )
    attack = result["npxg"] + result["xa"]
    result["attack_share"] = 100 * attack / result["team_attack"].where(result["team_attack"] > 0)
    return result


def run(competition: str = "La_liga") -> None:
    df = rate_players(aggregate(load_matches(competition)))
    columns = [
        "player_id", "season", "team_id", "position", "profile", "minutes", "rating",
        "overall_rating", "attack_share",
    ]
    df = df[columns].astype(object)
    rows = df.where(df.notna(), None).assign(competition=competition).to_dict(orient="records")
    with get_engine().begin() as conn:
        conn.execute(
            text("DELETE FROM marts.player_performance WHERE competition = :competition"),
            {"competition": competition},
        )
        if rows:
            conn.execute(
                text(
                    f"""
                    INSERT INTO marts.player_performance ({", ".join(rows[0])})
                    VALUES ({", ".join(":" + c for c in rows[0])})
                    """
                ),
                rows,
            )
    print(f"marts.player_performance actualizado: {len(rows)} filas")


if __name__ == "__main__":
    run(*sys.argv[1:2])
