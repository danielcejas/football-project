"""Lleva staging.pitchapi_* a core.players, core.player_match_stats y core.team_match_stats.

Los partidos ya deben estar en core.matches (src.flows.club_pipeline).

Los jugadores se identifican por su ID de PitchAPI y no se cruzan con los de Understat: si
Understat vuelve, habrá que unirlos antes de cargar la misma temporada de ambas fuentes, o
cada jugador saldría dos veces.
"""

from sqlalchemy import text

from src.db.connection import get_engine

STAGING_WITH_MATCH = """
    FROM staging.pitchapi_player_matches s
    LEFT JOIN core.teams ht ON ht.canonical_name = s.home_team
    LEFT JOIN core.teams at ON at.canonical_name = s.away_team
    LEFT JOIN core.matches m ON m.competition = s.competition AND m.season = s.season
        AND m.home_team_id = ht.id AND m.away_team_id = at.id
    WHERE s.competition = :competition AND s.season = :season
"""


def run(competition: str, season: str) -> None:
    params = {"competition": competition, "season": season}
    with get_engine().begin() as conn:
        missing = conn.execute(
            text(f"SELECT DISTINCT s.home_team, s.away_team {STAGING_WITH_MATCH} AND m.id IS NULL"), params
        ).fetchall()
        if missing:
            raise ValueError(f"Partidos de PitchAPI que no están en core.matches: {[tuple(r) for r in missing]}")

        # Nombre: el más reciente. Posición: la más repetida en todos sus partidos.
        conn.execute(
            text(
                """
                INSERT INTO core.players (canonical_name, pitchapi_player_id, position)
                SELECT (array_agg(player_name ORDER BY match_date DESC))[1],
                       pitchapi_player_id,
                       mode() WITHIN GROUP (ORDER BY position)
                FROM staging.pitchapi_player_matches
                GROUP BY pitchapi_player_id
                ON CONFLICT (pitchapi_player_id) DO UPDATE SET
                    canonical_name = EXCLUDED.canonical_name,
                    position = EXCLUDED.position
                """
            )
        )
        conn.execute(
            text(
                """
                DELETE FROM core.player_match_stats pms
                USING core.matches m, core.players p
                WHERE m.id = pms.match_id AND p.id = pms.player_id
                    AND p.pitchapi_player_id IS NOT NULL
                    AND m.competition = :competition AND m.season = :season
                """
            ),
            params,
        )
        result = conn.execute(
            text(
                f"""
                INSERT INTO core.player_match_stats (
                    match_id, player_id, team_id, position, minutes, goals, assists, shots,
                    key_passes, xg, xa, npxg
                )
                SELECT m.id, p.id, CASE WHEN s.team = s.home_team THEN ht.id ELSE at.id END,
                       s.position, s.minutes, s.goals, s.assists, s.shots, s.key_passes,
                       s.xg, s.xa, s.npxg
                {STAGING_WITH_MATCH.replace("WHERE", "JOIN core.players p ON p.pitchapi_player_id = s.pitchapi_player_id WHERE", 1)}
                """
            ),
            params,
        )
        print(f"core.player_match_stats {season}: {result.rowcount} filas")

        # El xG del equipo es la suma del de sus jugadores.
        result = conn.execute(
            text(
                """
                WITH xg AS (
                    SELECT match_id, team_id, SUM(xg) AS xg, SUM(npxg) AS npxg
                    FROM core.player_match_stats GROUP BY match_id, team_id
                )
                INSERT INTO core.team_match_stats (
                    match_id, team_id, is_home, goals_for, goals_against, xg, xga, npxg, npxga,
                    ppda, ppda_allowed, possession, field_tilt, box_entries, box_entries_allowed,
                    direct_speed
                )
                SELECT m.id, t.id, t.id = m.home_team_id,
                       CASE WHEN t.id = m.home_team_id THEN m.home_score ELSE m.away_score END,
                       CASE WHEN t.id = m.home_team_id THEN m.away_score ELSE m.home_score END,
                       own.xg, opp.xg, own.npxg, opp.npxg, s.ppda, o.ppda, s.possession,
                       s.field_tilt, s.box_entries, o.box_entries, s.direct_speed
                FROM staging.pitchapi_team_matches s
                JOIN staging.pitchapi_team_matches o
                    ON o.pitchapi_match_id = s.pitchapi_match_id AND o.team <> s.team
                JOIN core.teams t ON t.canonical_name = s.team
                JOIN core.teams ot ON ot.canonical_name = o.team
                JOIN core.teams ht ON ht.canonical_name = s.home_team
                JOIN core.teams at ON at.canonical_name = s.away_team
                JOIN core.matches m ON m.competition = s.competition AND m.season = s.season
                    AND m.home_team_id = ht.id AND m.away_team_id = at.id
                JOIN xg own ON own.match_id = m.id AND own.team_id = t.id
                JOIN xg opp ON opp.match_id = m.id AND opp.team_id = ot.id
                WHERE s.competition = :competition AND s.season = :season
                ON CONFLICT (match_id, team_id) DO UPDATE SET
                    goals_for = EXCLUDED.goals_for, goals_against = EXCLUDED.goals_against,
                    xg = EXCLUDED.xg, xga = EXCLUDED.xga,
                    npxg = EXCLUDED.npxg, npxga = EXCLUDED.npxga,
                    ppda = EXCLUDED.ppda, ppda_allowed = EXCLUDED.ppda_allowed,
                    possession = EXCLUDED.possession, field_tilt = EXCLUDED.field_tilt,
                    box_entries = EXCLUDED.box_entries,
                    box_entries_allowed = EXCLUDED.box_entries_allowed,
                    direct_speed = EXCLUDED.direct_speed
                """
            ),
            params,
        )
        print(f"core.team_match_stats {season}: {result.rowcount} filas")
