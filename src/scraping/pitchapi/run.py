"""Descarga las estadísticas de jugadores y equipos de una temporada y carga staging.*

Uso: python -m src.scraping.pitchapi.run [competition] [season]
Por defecto: La_liga y la temporada actual.

Solo pide los partidos que faltan, así que se puede cortar y relanzar. Los descargados
durante los días siguientes a jugarse se vuelven a pedir, por si se corrigen los datos.
"""

import sys

from sqlalchemy import text

from src.db.connection import get_engine
from src.etl.clean_pitchapi import load_match, parse_match, parse_team_match
from src.scraping.pitchapi.client import create_session, fetch_finished_matches, fetch_match
from src.seasons import current_season

CORRECTION_DAYS = 3


def _settled_match_ids(table: str) -> set[str]:
    with get_engine().connect() as conn:
        return set(
            conn.execute(
                text(
                    f"""
                    SELECT DISTINCT pitchapi_match_id FROM staging.{table}
                    WHERE loaded_at::date > match_date + :days
                    """
                ),
                {"days": CORRECTION_DAYS},
            ).scalars()
        )


def run(competition: str = "La_liga", season: str | None = None) -> None:
    season = season or current_season()
    session = create_session()
    matches = fetch_finished_matches(session, competition, season)
    players_done = _settled_match_ids("pitchapi_player_matches")
    teams_done = _settled_match_ids("pitchapi_team_matches")
    pending = [m for m in matches if m["id"] not in players_done & teams_done]
    print(f"PitchAPI {season}: {len(matches)} partidos jugados, {len(pending)} por descargar")
    for i, match in enumerate(pending, start=1):
        if match["id"] not in players_done:
            players, lineups = fetch_match(session, match["id"], "players", "lineups")
            load_match("pitchapi_player_matches", parse_match(match, players, lineups, competition, season))
        if match["id"] not in teams_done:
            (advanced,) = fetch_match(session, match["id"], "advanced")
            load_match("pitchapi_team_matches", parse_team_match(match, advanced, competition, season))
        if i % 50 == 0 or i == len(pending):
            print(f"[{i}/{len(pending)}]", flush=True)


if __name__ == "__main__":
    run(*sys.argv[1:3])
