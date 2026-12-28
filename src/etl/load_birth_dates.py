"""Rellena core.players.birth_date.

Primero carga player_birth_dates.csv, que tiene la fecha y la fuente de cada jugador ya
revisado. A quien no esté ahí (fichajes nuevos) lo busca en Wikipedia y Wikidata. Al final
lista a los que sigan sin fecha: hay que añadirlos a mano al CSV. El CSV manda siempre, así
que también sirve para corregir una fecha equivocada.

Uso: python -m src.etl.load_birth_dates
"""

import csv
from datetime import date
from pathlib import Path

import requests
from sqlalchemy import text

from src.db.connection import get_engine
from src.scraping.wikidata.birth_dates import create_session, find_birth_date

CSV_PATH = Path(__file__).with_name("player_birth_dates.csv")
MIN_AGE, MAX_AGE = 14, 45


def read_csv() -> list[dict]:
    with CSV_PATH.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def plausible(birth_date: str) -> bool:
    return MIN_AGE <= (date.today() - date.fromisoformat(birth_date)).days / 365.25 <= MAX_AGE


UPDATE = text(
    """
    UPDATE core.players SET birth_date = :birth_date, birth_date_source = :source
    WHERE pitchapi_player_id = :pitchapi_player_id
    """
)
# Con su último equipo.
MISSING = text(
    """
    SELECT DISTINCT ON (p.id) p.pitchapi_player_id, p.canonical_name AS player, s.team
    FROM core.players p
    JOIN staging.pitchapi_player_matches s ON s.pitchapi_player_id = p.pitchapi_player_id
    WHERE p.birth_date IS NULL
    ORDER BY p.id, s.match_date DESC
    """
)


def run() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(UPDATE, read_csv())
        missing = conn.execute(MISSING).fetchall()

    session = create_session()
    pending = []
    for row in missing:
        try:
            found = find_birth_date(session, row.player, row.team)
        except requests.RequestException as error:
            print(f"No se pudo buscar a {row.player}: {error}")
            found = None
        if found and plausible(found[0]):
            with engine.begin() as conn:
                conn.execute(UPDATE, {
                    "birth_date": found[0], "source": found[1],
                    "pitchapi_player_id": row.pitchapi_player_id,
                })
            print(f"Fecha encontrada: {row.player} ({row.team}), {found[0]}, {found[1]}")
        else:
            pending.append(row)

    if pending:
        print(f"Jugadores sin fecha de nacimiento ({len(pending)}), añádelos a {CSV_PATH.name}:")
        for row in pending:
            print(f"  {row.pitchapi_player_id}  {row.player} ({row.team})")
    else:
        print("Todos los jugadores tienen fecha de nacimiento")


if __name__ == "__main__":
    run()
