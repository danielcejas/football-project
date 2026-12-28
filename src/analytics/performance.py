"""Nota de rendimiento por posición, de 0 a 100: en qué percentil está un jugador frente a
los de su mismo puesto, en la misma liga y temporada.

Sustituye en el dashboard a la valoración Moneyball, que necesita valores de mercado. No
dice si un jugador es caro o barato, solo cuánto rinde, pero cubre también a defensas y
porteros.

Cálculo, dentro de cada posición y temporada:
1. Cada estadística se pasa a valor por 90' y se estandariza (desviaciones típicas respecto
   a la media de su puesto), recortada a ±3 para que un dato extremo no decida la nota.
2. Se hace la media ponderada con los pesos de WEIGHTS, elegidos a mano.
3. Se acerca a la media a quien ha jugado poco: con 450' cuenta la mitad, con 1.350' el 75 %.
4. La nota es el percentil del resultado.

Los datos defensivos no se ajustan por posesión. Medido con La Liga 2025/26 y 2026/27, sin
ajustar apenas dependen de lo bueno que sea el equipo (correlación con su Elo de -0,15 a
0,05 en defensas), y el ajuste habitual la subía hasta 0,43: premiaría a los equipos
grandes.

Limitaciones: laterales y centrales comparten grupo, lo que perjudica a los laterales
ofensivos; jugar en un equipo grande facilita los datos ofensivos; las acciones
defensivas miden actividad, no calidad de colocación; y la nota de los porteros es la menos
fiable, porque los goles evitados varían mucho de una temporada a otra.
"""

import pandas as pd

MIN_MINUTES = 450
SHRINKAGE_MINUTES = 450
MAX_Z = 3.0

# Estadística -> peso. Negativo: cuanto menos, mejor.
WEIGHTS = {
    "F": {"npxg": 3, "goals": 2, "xa": 2, "assists": 1, "key_passes": 1, "duel_rate": 1},
    "M": {
        "xa": 2, "key_passes": 1, "npxg": 2, "goals": 1, "assists": 1,
        "tackles": 1, "interceptions": 1, "recoveries": 1.5, "duel_rate": 1.5,
    },
    "D": {
        "duel_rate": 3, "tackles": 1.5, "interceptions": 1.5, "clearances": 1,
        "shot_blocks": 1, "recoveries": 1, "xa": 1, "npxg": 0.5,
    },
    "GK": {"goals_prevented": 4, "save_rate": 2, "goals_conceded": -1},
}
RATE_COLS = {"duel_rate", "save_rate"}
COUNT_COLS = sorted({c for weights in WEIGHTS.values() for c in weights} - RATE_COLS)


def _ratio(part: pd.Series, rest: pd.Series) -> pd.Series:
    total = part + rest
    return part / total.where(total > 0)


def rate_players(df: pd.DataFrame) -> pd.DataFrame:
    """df: una fila por jugador-temporada con season, position, minutes, los totales de
    COUNT_COLS, duels_won, duels_lost y saves. Devuelve los jugadores con minutos y posición
    suficientes, con la columna rating añadida."""
    df = df[(df["minutes"] >= MIN_MINUTES) & df["position"].isin(WEIGHTS)].copy()
    df["duel_rate"] = _ratio(df["duels_won"], df["duels_lost"])
    df["save_rate"] = _ratio(df["saves"], df["goals_conceded"])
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
