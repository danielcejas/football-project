"""Actualiza las estadísticas y el Elo de jugadores desde PitchAPI.

Uso: python -m src.flows.player_pipeline [season ...]
Sin argumentos usa las dos temporadas del plan gratuito: la anterior y la actual.
Antes hay que ejecutar src.flows.club_pipeline, que carga los partidos.
"""

import sys

from src.analytics.compute_rankings import compute_and_store
from src.etl.build_core_pitchapi import run as build_core
from src.scraping.pitchapi.run import run as scrape
from src.seasons import seasons_since_first


def run(seasons: list[str] | None = None, competition: str = "La_liga") -> None:
    for season in sorted(seasons or seasons_since_first()[-2:]):
        scrape(competition, season)
        build_core(competition, season)
        compute_and_store(competition, season)


if __name__ == "__main__":
    run(sys.argv[1:])
