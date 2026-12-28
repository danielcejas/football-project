"""Parsea los CSV de football-data.co.uk y los carga en staging.football_data_matches."""

import csv
import datetime
import io

from sqlalchemy import text

from src.db.connection import get_engine

# Nombre en football-data -> nombre canónico (el de Understat, para que ambas fuentes
# compartan equipo en core.teams).
TEAM_NAMES = {
    "Alaves": "Alaves",
    "Almeria": "Almeria",
    "Ath Bilbao": "Athletic Club",
    "Ath Madrid": "Atletico Madrid",
    "Barcelona": "Barcelona",
    "Betis": "Real Betis",
    "Cadiz": "Cadiz",
    "Celta": "Celta Vigo",
    "Elche": "Elche",
    "Espanol": "Espanyol",
    "Getafe": "Getafe",
    "Girona": "Girona",
    "Granada": "Granada",
    "La Coruna": "Deportivo La Coruna",
    "Las Palmas": "Las Palmas",
    "Leganes": "Leganes",
    "Levante": "Levante",
    "Malaga": "Malaga",
    "Mallorca": "Mallorca",
    "Osasuna": "Osasuna",
    "Oviedo": "Real Oviedo",
    "Real Madrid": "Real Madrid",
    "Santander": "Racing Santander",
    "Sevilla": "Sevilla",
    "Sociedad": "Real Sociedad",
    "Valencia": "Valencia",
    "Valladolid": "Real Valladolid",
    "Vallecano": "Rayo Vallecano",
    "Villarreal": "Villarreal",
}

INT_COLUMNS = {
    "home_shots": "HS",
    "away_shots": "AS",
    "home_shots_on_target": "HST",
    "away_shots_on_target": "AST",
    "home_corners": "HC",
    "away_corners": "AC",
    "home_fouls": "HF",
    "away_fouls": "AF",
    "home_yellow_cards": "HY",
    "away_yellow_cards": "AY",
    "home_red_cards": "HR",
    "away_red_cards": "AR",
}


def _team(name: str) -> str:
    if name not in TEAM_NAMES:
        raise ValueError(f"Equipo de football-data sin nombre canónico: {name!r}. Añádelo a TEAM_NAMES.")
    return TEAM_NAMES[name]


def parse_matches(csv_text: str) -> list[dict]:
    """Un dict por partido jugado. Las filas vacías o sin marcador se ignoran."""
    matches = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        if not row.get("HomeTeam") or not row.get("FTHG") or not row.get("FTAG"):
            continue
        match = {
            "match_date": datetime.datetime.strptime(row["Date"], "%d/%m/%Y").date(),
            "home_team": _team(row["HomeTeam"]),
            "away_team": _team(row["AwayTeam"]),
            "home_goals": int(row["FTHG"]),
            "away_goals": int(row["FTAG"]),
            "home_xg": float(row["HxG"]) if row.get("HxG") else None,
            "away_xg": float(row["AxG"]) if row.get("AxG") else None,
        }
        for column, source in INT_COLUMNS.items():
            match[column] = int(row[source]) if row.get(source) else None
        matches.append(match)
    return matches


def load_matches(raw_file_id: int, matches: list[dict], competition: str, season: str) -> int:
    if not matches:
        return 0
    rows = [
        {"raw_file_id": raw_file_id, "competition": competition, "season": season, **match}
        for match in matches
    ]
    key = ("competition", "season", "home_team", "away_team")
    columns = list(rows[0])
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in key)
    with get_engine().begin() as conn:
        conn.execute(
            text(
                f"""
                INSERT INTO staging.football_data_matches ({", ".join(columns)})
                VALUES ({", ".join(":" + c for c in columns)})
                ON CONFLICT ({", ".join(key)}) DO UPDATE SET {updates}
                """
            ),
            rows,
        )
    return len(rows)
