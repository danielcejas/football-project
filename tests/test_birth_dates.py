from datetime import date

from src.etl.load_birth_dates import plausible, read_csv
from src.scraping.wikidata.birth_dates import birth_date, mentions_club, same_name


def _entity(*dates, occupation="Q937857", precision=11):
    def claim(value, rank="normal"):
        return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}

    return {"claims": {
        "P106": [claim({"id": occupation})],
        "P569": [claim({"time": f"+{d}T00:00:00Z", "precision": precision}, rank) for d, rank in dates],
    }}


def test_csv_has_one_plausible_date_and_a_source_per_player():
    rows = read_csv()
    ids = [row["pitchapi_player_id"] for row in rows]
    assert len(ids) == len(set(ids))
    for row in rows:
        assert date.fromisoformat(row["birth_date"]) and plausible(row["birth_date"]), row
        assert row["source"].startswith("https://"), row


def test_same_name():
    assert same_name("Marcos Alonso", "Marcos Alonso Mendoza")
    assert same_name("Alvaro Garcia", "Álvaro García")
    assert not same_name("Rodri", "Rodri Mendoza")
    assert not same_name("Juan Cruz", "Juan Hernández")


def test_birthplace_does_not_count_as_club():
    assert not mentions_club("Pepe (Valencia, 1 de enero de 2000) es un futbolista del Getafe C. F.", "Valencia")
    assert mentions_club("Pepe (Cuenca, 2000) juega en el Deportivo Alavés.", "Alaves")


def test_only_a_single_complete_date_is_accepted():
    assert birth_date(_entity(("2003-08-06", "normal"))) == "2003-08-06"
    assert birth_date(_entity(("2003-08-06", "normal"), ("2003-08-16", "normal"))) is None
    assert birth_date(_entity(("2003-08-06", "preferred"), ("2003-08-16", "normal"))) == "2003-08-06"
    assert birth_date(_entity(("2006-01-01", "normal"), precision=9)) is None
    assert birth_date(_entity(("2003-08-06", "normal"), occupation="Q1")) is None
