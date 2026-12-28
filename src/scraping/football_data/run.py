"""Descarga los resultados de una temporada de football-data.co.uk y carga staging.*

Uso: python -m src.scraping.football_data.run [competition] [season]
Por defecto: La_liga y la temporada actual.
"""

import sys

from src.etl.clean_football_data import load_matches, parse_matches
from src.scraping.base import RateLimitedSession
from src.scraping.football_data.client import fetch_season_csv
from src.seasons import current_season


def run(competition: str = "La_liga", season: str | None = None) -> None:
    season = season or current_season()
    raw_id, csv_text = fetch_season_csv(RateLimitedSession(), competition, season)
    n = load_matches(raw_id, parse_matches(csv_text), competition, season)
    print(f"staging.football_data_matches {season}: {n} partidos")


if __name__ == "__main__":
    run(*sys.argv[1:3])
