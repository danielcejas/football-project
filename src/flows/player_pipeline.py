"""Actualiza las estadísticas y el Elo de jugadores desde PitchAPI, la nota de
rendimiento, las similitudes de jugadores y de estilo de equipo, y las edades que falten.

Uso: python -m src.flows.player_pipeline [season ...]
Sin argumentos usa las dos temporadas del plan gratuito: la anterior y la actual.
Antes hay que ejecutar src.flows.club_pipeline, que carga los partidos.
"""

import sys

from src.analytics.compute_performance import run as compute_performance
from src.analytics.compute_rankings import compute_and_store
from src.analytics.compute_similarity import run as compute_similarity
from src.analytics.compute_team_style import run as compute_team_style
from src.etl.build_core_pitchapi import run as build_core
from src.etl.load_birth_dates import run as load_birth_dates
from src.scraping.pitchapi.run import run as scrape
from src.seasons import seasons_since_first


def run(seasons: list[str] | None = None, competition: str = "La_liga") -> None:
    for season in sorted(seasons or seasons_since_first()[-2:]):
        scrape(competition, season)
        build_core(competition, season)
        compute_and_store(competition, season)
    compute_performance(competition)
    compute_similarity(competition)
    compute_team_style(competition)
    load_birth_dates()


if __name__ == "__main__":
    run(sys.argv[1:])
