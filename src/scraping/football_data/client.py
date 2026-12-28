"""Cliente de football-data.co.uk: un CSV público por liga y temporada."""

from sqlalchemy import text

from src.db.connection import get_engine
from src.scraping.base import RateLimitedSession

BASE_URL = "https://www.football-data.co.uk/mmz4281"
DIVISIONS = {"La_liga": "SP1"}


def season_url(competition: str, season: str) -> str:
    """'2026' -> .../2627/SP1.csv"""
    start = int(season)
    return f"{BASE_URL}/{start % 100:02d}{(start + 1) % 100:02d}/{DIVISIONS[competition]}.csv"


def fetch_season_csv(session: RateLimitedSession, competition: str, season: str) -> tuple[int, str]:
    """Devuelve (raw_file_id, csv)."""
    url = season_url(competition, season)
    csv_text = session.get(url).content.decode("utf-8-sig")
    with get_engine().begin() as conn:
        raw_id = conn.execute(
            text(
                """
                INSERT INTO raw.football_data_files (url, competition, season, csv)
                VALUES (:url, :competition, :season, :csv)
                RETURNING id
                """
            ),
            {"url": url, "competition": competition, "season": season, "csv": csv_text},
        ).scalar_one()
    return raw_id, csv_text
