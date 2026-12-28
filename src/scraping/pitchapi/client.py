"""Cliente de PitchAPI (https://pitchapi.dev/docs). Necesita PITCHAPI_KEY en .env.

El plan gratuito da la temporada actual y la anterior, con 15.000 peticiones al día y 600
por minuto. Sus condiciones prohíben usar los datos para apuestas.
"""

import json
import os

from sqlalchemy import text

from src.db.connection import get_engine  # al importarse carga .env
from src.scraping.base import RateLimitedSession

BASE_URL = "https://api.pitchapi.dev/v1"
LEAGUE_IDS = {"La_liga": "l_0ErfuF"}


def create_session() -> RateLimitedSession:
    key = os.environ.get("PITCHAPI_KEY", "").strip()
    if not key:
        raise RuntimeError("Falta PITCHAPI_KEY en .env. Consíguela gratis en https://pitchapi.dev/get-api-key")
    return RateLimitedSession(min_interval_seconds=0.25, headers={"X-API-KEY": key})


def fetch_finished_matches(session: RateLimitedSession, competition: str, season: str) -> list[dict]:
    season_name = f"{season}/{int(season) + 1}"
    response = session.get(
        f"{BASE_URL}/leagues/{LEAGUE_IDS[competition]}/matches", params={"season": season_name}
    )
    return [m for m in response.json()["data"]["matches"] if m["status"] == "finished"]


def fetch_match(session: RateLimitedSession, match_id: str, *endpoints: str) -> list:
    """Pide /matches/{id}/{endpoint} para cada endpoint, guarda las respuestas en raw y las
    devuelve en el mismo orden."""
    payloads = {
        endpoint: session.get(f"{BASE_URL}/matches/{match_id}/{endpoint}").json()["data"]
        for endpoint in endpoints
    }
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO raw.pitchapi_responses (endpoint, pitchapi_match_id, payload)
                VALUES (:endpoint, :match_id, CAST(:payload AS JSONB))
                """
            ),
            [
                {"endpoint": endpoint, "match_id": match_id, "payload": json.dumps(payload)}
                for endpoint, payload in payloads.items()
            ],
        )
    return list(payloads.values())
