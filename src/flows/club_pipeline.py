"""Actualiza resultados y Elo de clubes desde football-data.co.uk.

Uso: python -m src.flows.club_pipeline [season ...]
Sin argumentos carga desde 2023/24 hasta la temporada actual.

El Elo de cada temporada parte del final de la anterior, así que se procesan en orden y,
si se corrige una temporada antigua, hay que recalcular también las siguientes.
"""

import sys

from src.analytics.compute_rankings import compute_and_store
from src.etl.build_core_football_data import run as build_core
from src.scraping.football_data.run import run as scrape
from src.seasons import seasons_since_first


def run(seasons: list[str] | None = None, competition: str = "La_liga") -> None:
    for season in sorted(seasons or seasons_since_first()):
        scrape(competition, season)
        build_core(competition, season)
        compute_and_store(competition, season)


if __name__ == "__main__":
    run(sys.argv[1:])
