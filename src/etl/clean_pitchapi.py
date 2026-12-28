"""Parsea las respuestas de PitchAPI y las carga en staging.pitchapi_*."""

from sqlalchemy import text

from src.db.connection import get_engine

# Solo los nombres que difieren del canónico (el de Understat).
TEAM_NAMES = {
    "Atlético Madrid": "Atletico Madrid",
    "Deportivo A Coruña": "Deportivo La Coruna",
    "Deportivo Alavés": "Alaves",
    "Málaga": "Malaga",
}

WINGER_SLOTS = {82, 83, 87, 88}
SUBSTITUTE_POSITIONS = {0: "GK", 1: "D", 2: "M", 3: "F"}

# columna -> clave en PitchAPI. La API omite muchas estadísticas cuando valen cero.
ZERO_IF_MISSING = {
    "goals": "goals",
    "assists": "assists",
    "shots": "total_shots",
    "key_passes": "chances_created",
    "xg": "expected_goals",
    "xa": "expected_assists",
    "npxg": "expected_goals_non_penalty",
    "penalties_missed": "missed_penalty",
    "dribbles": "dribbles_succeeded",
    "dribbled_past": "dribbled_past",
    "big_chances_created": "big_chance_created_team_title",
    "final_third_passes": "passes_into_final_third",
    "crosses_completed": "accurate_crosses",
    "aerials_won": "aerials_won",
    "long_balls_completed": "long_balls_accurate",
    "passes_completed": "accurate_passes",
}
NULL_IF_MISSING = {
    "tackles": "matchstats.headers.tackles",
    "interceptions": "interceptions",
    "clearances": "clearances",
    "shot_blocks": "shot_blocks",
    "recoveries": "recoveries",
    "duels_won": "duel_won",
    "duels_lost": "duel_lost",
    "saves": "saves",
    "goals_conceded": "goals_conceded",
    "goals_prevented": "goals_prevented",
    "sweeper_actions": "keeper_sweeper",
    "high_claims": "keeper_high_claim",
}


def starter_position(position_id: int | None) -> str | None:
    """El hueco en la formación crece desde la portería: 11 es el portero, 3x la línea
    defensiva, 5x carrileros, 6x-9x centro del campo, 10x+ delanteros. Los extremos de un
    4-2-3-1 están en la línea 8x, pero cuentan como delanteros: es como la propia API
    clasifica a esos jugadores cuando son suplentes."""
    if position_id is None or position_id < 0:
        return None
    if position_id < 20:
        return "GK"
    if position_id < 60:
        return "D"
    return "F" if position_id >= 100 or position_id in WINGER_SLOTS else "M"


def lineup_positions(lineups: dict) -> dict[str, str | None]:
    positions = {}
    for side in ("home", "away"):
        for player in lineups[side].get("starters") or []:
            positions[player["player_id"]] = starter_position(player.get("position_id"))
        for player in lineups[side].get("subs") or []:
            positions[player["player_id"]] = SUBSTITUTE_POSITIONS.get(player.get("position_id"))
    return positions


def _flat_stats(player: dict) -> dict:
    return {
        stat["key"]: stat["stat"].get("value")
        for group in player["stats"]
        for stat in group["stats"].values()
    }


def _attempts(player: dict, key: str) -> int | None:
    """Intentos de una estadística que la API da como acierto sobre total."""
    for group in player["stats"]:
        for stat in group["stats"].values():
            if stat["key"] == key:
                return stat["stat"].get("total")
    return None


def _teams(match: dict) -> dict[str, str]:
    return {
        match[side]["id"]: TEAM_NAMES.get(match[side]["name"], match[side]["name"])
        for side in ("home_team", "away_team")
    }


def _match_columns(match: dict, competition: str, season: str) -> dict:
    teams = _teams(match)
    return {
        "pitchapi_match_id": match["id"],
        "competition": competition,
        "season": season,
        "match_date": match["date"],
        "home_team": teams[match["home_team"]["id"]],
        "away_team": teams[match["away_team"]["id"]],
    }


def parse_team_match(match: dict, advanced: dict, competition: str, season: str) -> list[dict]:
    """Un dict por equipo."""
    teams = _teams(match)
    return [
        {
            **_match_columns(match, competition, season),
            "team": teams[side["team"]["id"]],
            "ppda": side["defending"]["ppda"],
            "possession": side["territory"]["possession_pct"],
            "field_tilt": side["territory"]["field_tilt"],
            "box_entries": side["territory"]["box_entries"],
            "direct_speed": side["tempo"]["direct_speed"],
        }
        for side in advanced["teams"]
    ]


def parse_match(match: dict, players: list[dict], lineups: dict, competition: str, season: str) -> list[dict]:
    """Un dict por jugador que participó."""
    teams = _teams(match)
    positions = lineup_positions(lineups)
    slots = {
        starter["player_id"]: (starter.get("position_id"), lineups[side].get("formation"))
        for side in ("home", "away")
        for starter in lineups[side].get("starters") or []
    }
    rows = []
    for player in players:
        stats = _flat_stats(player)
        if not stats.get("minutes_played"):
            continue
        player_id = player["player"]["id"]
        slot, formation = slots.get(player_id, (None, None))
        rows.append(
            {
                **_match_columns(match, competition, season),
                "pitchapi_player_id": player_id,
                "team": teams[player["team_id"]],
                "player_name": player["player"]["name"],
                "position": positions.get(player_id),
                "lineup_slot": slot,
                "formation": formation,
                "minutes": stats["minutes_played"],
                **{column: stats.get(key) or 0 for column, key in ZERO_IF_MISSING.items()},
                **{column: stats.get(key) for column, key in NULL_IF_MISSING.items()},
                "passes_attempted": _attempts(player, "accurate_passes") or 0,
                "long_balls_attempted": _attempts(player, "long_balls_accurate") or 0,
            }
        )
    return rows


def load_match(table: str, rows: list[dict]) -> None:
    """Sustituye el partido entero, por si una corrección quita a algún jugador."""
    if not rows:
        return
    columns = list(rows[0])
    with get_engine().begin() as conn:
        conn.execute(
            text(f"DELETE FROM staging.{table} WHERE pitchapi_match_id = :id"),
            {"id": rows[0]["pitchapi_match_id"]},
        )
        conn.execute(
            text(
                f"""
                INSERT INTO staging.{table} ({", ".join(columns)})
                VALUES ({", ".join(":" + c for c in columns)})
                """
            ),
            rows,
        )
