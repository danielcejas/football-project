"""Las temporadas se identifican por su año de inicio: '2026' es la 2026/27."""

import datetime

FIRST_SEASON = 2023


def current_season(today: datetime.date | None = None) -> str:
    """La temporada cambia el 1 de julio."""
    today = today or datetime.date.today()
    return str(today.year if today.month >= 7 else today.year - 1)


def seasons_since_first(today: datetime.date | None = None) -> list[str]:
    """Todas las temporadas cubiertas, de la más antigua a la actual."""
    return [str(year) for year in range(FIRST_SEASON, int(current_season(today)) + 1)]
