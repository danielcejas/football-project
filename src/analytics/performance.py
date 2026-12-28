"""Nota de rendimiento por posición, de 0 a 100: en qué percentil está un jugador frente a
los de su mismo puesto, en la misma liga y temporada.

Sustituye en el dashboard a la valoración Moneyball, que necesita valores de mercado. No
dice si un jugador es caro o barato, solo cuánto rinde, pero cubre también a los defensas.

Cálculo, dentro de cada posición y temporada:
1. Cada estadística se pasa a valor por 90' y se estandariza (desviaciones típicas respecto
   a la media de su puesto), recortada a ±3 para que un dato extremo no decida la nota.
2. Se hace la media ponderada con los pesos de WEIGHTS, elegidos a mano.
3. Se acerca a la media a quien ha jugado poco: con 450' cuenta la mitad, con 1.350' el 75 %.
4. La nota es el percentil del resultado.

Los defensas se dividen en centrales (CB) y laterales (FB) según dónde hayan sido titulares
más veces esa temporada (issue #44): compararlos juntos hundía a los laterales ofensivos.
Un carrilero de una defensa de tres cuenta como lateral.

Los datos defensivos no se ajustan por posesión. Medido con La Liga 2025/26 y 2026/27, sin
ajustar apenas dependen de lo bueno que sea el equipo (correlación con su Elo de -0,15 a
0,05 en defensas), y el ajuste habitual la subía hasta 0,43: premiaría a los equipos
grandes.

La nota tampoco descuenta la ventaja ofensiva de jugar en un equipo grande (issue #44):
restar la mitad sacaba a Lamine Yamal y Raphinha de los 12 mejores delanteros y hacía la nota
menos estable entre temporadas (de 0,57 a 0,46 en delanteros). En su lugar se guarda aparte
attack_share, la parte del ataque de su equipo que genera cada jugador, que no depende del
nivel del equipo pero favorece a la estrella de uno flojo.

Limitaciones: jugar en un equipo grande facilita los datos ofensivos; las acciones
defensivas miden actividad, no calidad de colocación.

Los porteros no tienen nota (issue #44). Medido con 43 porteros-temporada de 900' o más,
partiendo sus partidos en dos mitades, lo que dice si paran bien no se repite (goles
evitados -0,12; paradas por 90' 0,15): sería sobre todo ruido. Lo que sí se repite es su estilo
(acierto en el pase 0,83; salidas 0,72; balones aéreos 0,41), pero más salidas o más pases no es
ser mejor portero. Sus estadísticas están en marts.goalkeeper_stats.
"""

import pandas as pd

MIN_MINUTES = 450
SHRINKAGE_MINUTES = 450
MAX_Z = 3.0

# Estadística -> peso.
WEIGHTS = {
    "F": {"npxg": 3, "goals": 2, "xa": 2, "assists": 1, "key_passes": 1, "duel_rate": 1},
    "M": {
        "xa": 2, "key_passes": 1, "npxg": 2, "goals": 1, "assists": 1,
        "tackles": 1, "interceptions": 1, "recoveries": 1.5, "duel_rate": 1.5,
    },
    "CB": {
        "duel_rate": 3, "interceptions": 1.5, "clearances": 1.5, "tackles": 1,
        "shot_blocks": 1, "recoveries": 1,
    },
    "FB": {
        "duel_rate": 2, "tackles": 1.5, "recoveries": 1.5, "interceptions": 1,
        "xa": 2, "key_passes": 1, "assists": 0.5, "npxg": 0.5,
    },
}
RATE_COLS = {"duel_rate"}
COUNT_COLS = sorted({c for weights in WEIGHTS.values() for c in weights} - RATE_COLS)


def defender_group(starts_as_center_back: int, starts: int) -> str | None:
    """CB o FB según el puesto en el que más haya salido de titular. Con empate, CB. Sin
    titularidades no se puede saber y se queda fuera."""
    if not starts:
        return None
    return "CB" if starts_as_center_back * 2 >= starts else "FB"


def _ratio(part: pd.Series, rest: pd.Series) -> pd.Series:
    total = part + rest
    return part / total.where(total > 0)


def rate_players(df: pd.DataFrame) -> pd.DataFrame:
    """df: una fila por jugador-temporada con season, position, minutes, los totales de
    COUNT_COLS, duels_won y duels_lost. Los defensas ya deben venir como CB o FB
    (defender_group). Devuelve los jugadores con minutos y posición
    suficientes, con la columna rating añadida."""
    df = df[(df["minutes"] >= MIN_MINUTES) & df["position"].isin(WEIGHTS)].copy()
    df["duel_rate"] = _ratio(df["duels_won"], df["duels_lost"])
    for col in COUNT_COLS:
        df[col] = df[col] * 90 / df["minutes"]

    rated = []
    for (_, position), group in df.groupby(["season", "position"]):
        weights = WEIGHTS[position]
        stats = group[list(weights)].astype(float)
        spread = stats.std(ddof=0)
        # sin dato o sin variación en el puesto -> cuenta como la media
        z = ((stats - stats.mean()) / spread.where(spread > 0)).clip(-MAX_Z, MAX_Z).fillna(0)
        score = (z * pd.Series(weights)).sum(axis=1) / sum(abs(w) for w in weights.values())
        score *= group["minutes"] / (group["minutes"] + SHRINKAGE_MINUTES)
        percentile = (score.rank() - 0.5) / len(score) * 100
        rated.append(group.assign(rating=percentile))
    return pd.concat(rated) if rated else df.assign(rating=pd.Series(dtype=float))
