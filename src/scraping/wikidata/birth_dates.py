"""Busca la fecha de nacimiento de un jugador en Wikipedia y Wikidata (datos CC0).

Solo da por bueno a un candidato si coinciden el nombre y el club (el que cita la
introducción de su artículo) y tiene una única fecha completa. Con nombre y país no basta: hay
otro Álvaro García español, y al del Rayo le pondría la edad equivocada. Ante la duda no
devuelve nada.
"""

import re
import time
import unicodedata

import requests

WIKIPEDIA_URL = "https://es.wikipedia.org/w/api.php"
WIKIDATA_URL = "https://www.wikidata.org/w/api.php"
FOOTBALLER = "Q937857"
DAY_PRECISION = 11
REQUEST_INTERVAL_SECONDS = 1.5
MAX_ATTEMPTS = 4


def create_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = "football-analytics-script/0.1 (python-requests)"
    return session


def _get(session: requests.Session, url: str, **params) -> dict:
    for attempt in range(MAX_ATTEMPTS):
        time.sleep(REQUEST_INTERVAL_SECONDS)
        response = session.get(url, params={**params, "format": "json", "formatversion": 2}, timeout=30)
        if response.status_code != 429 and response.status_code < 500:
            break
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(int(response.headers.get("Retry-After", 10)) + 1)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise requests.RequestException(f"{url}: {data['error'].get('code')}")
    return data


def words(value: str) -> list[str]:
    ascii_value = unicodedata.normalize("NFKD", value.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+", ascii_value)


def same_name(name: str, candidate: str) -> bool:
    """Iguales, o uno contiene al otro ("Marcos Alonso" y "Marcos Alonso Mendoza"). Los
    apodos de una sola palabra tienen que ser idénticos."""
    a, b = words(name), words(candidate)
    if not a or not b:
        return False
    return a == b or (len(a) > 1 and set(a) <= set(b)) or (len(b) > 1 and set(b) <= set(a))


def mentions_club(intro: str, club: str) -> bool:
    """El paréntesis inicial se quita porque lleva el lugar de nacimiento ("Valencia")."""
    text = set(words(re.sub(r"\([^)]*\)", " ", intro)))
    return set(words(club)) - {"la"} <= text


def birth_date(entity: dict) -> str | None:
    """Fecha de nacimiento AAAA-MM-DD de un futbolista; None si falta, es incompleta o hay varias."""

    def values(prop: str) -> list:
        claims = [c for c in entity.get("claims", {}).get(prop, []) if c["rank"] != "deprecated"]
        claims = [c for c in claims if c["rank"] == "preferred"] or claims
        return [c["mainsnak"]["datavalue"]["value"] for c in claims if "datavalue" in c["mainsnak"]]

    occupations = {
        c["mainsnak"]["datavalue"]["value"]["id"]
        for c in entity.get("claims", {}).get("P106", []) if "datavalue" in c["mainsnak"]
    }
    if FOOTBALLER not in occupations:
        return None
    dates = {(v["time"][1:11], v["precision"]) for v in values("P569")}
    if len(dates) != 1:
        return None
    date, precision = dates.pop()
    return date if precision >= DAY_PRECISION else None


def find_birth_date(session: requests.Session, name: str, club: str) -> tuple[str, str] | None:
    """Devuelve (fecha, URL de Wikidata), o None si no hay un único candidato seguro."""
    found = _get(
        session, WIKIPEDIA_URL, action="query", generator="search",
        gsrsearch=f"{name} futbolista {club}", gsrlimit=5, prop="pageprops|extracts",
        ppprop="wikibase_item", exintro=1, explaintext=1, exlimit=5,
    )
    ids = [
        page["pageprops"]["wikibase_item"]
        for page in found.get("query", {}).get("pages", [])
        if "wikibase_item" in page.get("pageprops", {}) and mentions_club(page.get("extract", ""), club)
    ]
    if not ids:
        return None
    entities = _get(
        session, WIKIDATA_URL, action="wbgetentities", ids="|".join(ids),
        props="claims|labels|aliases", languages="es|en|mul",
    )["entities"]
    matches = []
    for entity_id, entity in entities.items():
        names = [label["value"] for label in entity.get("labels", {}).values()]
        names += [alias["value"] for group in entity.get("aliases", {}).values() for alias in group]
        date = birth_date(entity)
        if date and any(same_name(name, n) for n in names):
            matches.append((date, f"https://www.wikidata.org/wiki/{entity_id}"))
    return matches[0] if len(matches) == 1 else None
