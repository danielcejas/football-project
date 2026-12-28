"""Nota de rendimiento por puesto, de 0 a 100: en qué percentil está un jugador frente a los
de su mismo puesto, en la misma liga y temporada. No dice si es caro o barato, solo cuánto
rinde.

El puesto se decide partido a partido (src/analytics/roles.py). Quien juega de verdad en dos
puestos tiene una nota en cada uno, solo con sus partidos allí, y una global: la media de
ambas según los minutos.

Cálculo, dentro de cada puesto y temporada:
1. Cada estadística se pasa a valor por 90' y se estandariza (desviaciones típicas respecto a
   la media), recortada a ±3 para que un dato extremo no decida la nota.
2. Se hace la media ponderada con los pesos de PROFILES. Los eligió el equipo del proyecto en
   la issue #44, con la idea de que lo que un jugador hace (marcar, asistir) cuenta tanto o
   más que lo que se espera de él.
3. Se acerca a la media a quien ha jugado poco: con 450' cuenta la mitad, con 1.350' el 75 %.
4. La nota es el percentil del resultado.

Perfiles. En mediocentros, laterales y centrales hay dos repartos de pesos, porque un pivote
destructivo no tiene que crear como un organizador. BEST_PROFILE_SHARE dice cuánto pesa el
perfil en que mejor sale: todo en los mediocentros y el 75 % en la defensa, donde el otro
también cuenta porque un lateral o un central siempre tiene que defender. Si los dos perfiles
quedan a menos de BALANCED_MARGIN puntos, el jugador es "Completo"; solo cambia la etiqueta.

Detalles:
- Extremos y mediapuntas se miden juntos, cada uno con sus pesos: hay pocos mediapuntas (12
  en 2026/27) y sus números se parecen mucho a los de los extremos.
- Un penalti marcado cuenta como 0,5 goles y uno fallado resta 0,75.
- Los pases al último tercio son la parte de los de su equipo que da el jugador; en bruto
  ganaban los equipos con más balón.
- Solo en los centrales, los datos defensivos se corrigen a medias por la posesión: con el 68 %
  de balón, un central del Barcelona tiene menos que cortar. La corrección entera, o
  aplicarla a los laterales, premiaba a los equipos grandes.
- La nota no descuenta la ventaja ofensiva de jugar en un equipo grande: hacerlo la volvía
  menos estable. Por eso se guarda aparte attack_share, la parte del ataque de su equipo que
  genera cada jugador.

Los porteros no tienen nota. Medido con 43 porteros-temporada de 900' o más, partiendo sus
partidos en dos mitades, lo que dice si paran bien no se repite (goles evitados -0,12; paradas
por 90' 0,15). Sus estadísticas están en marts.goalkeeper_stats.

Limitaciones: defender se mide peor que atacar. Entre dos mitades de los partidos de un mismo
jugador, los datos defensivos se repiten poco en laterales (0,28) y centrales (0,34), así que
unos pocos puntos de diferencia ahí no dicen nada.
"""

import numpy as np
import pandas as pd

MIN_MINUTES = 450
SHRINKAGE_MINUTES = 450
MAX_Z = 3.0

PENALTY_XG = 0.79
PENALTY_SCORED_VALUE = 0.5
PENALTY_MISSED_COST = 0.75

# Puesto -> perfil -> estadística -> peso en %. Los perfiles sin nombre no se muestran.
PROFILES = {
    "ST": {None: {"goals": 30, "npxg": 25, "xa": 20, "key_passes": 10, "assists": 10, "duel_rate": 5}},
    "W": {None: {
        "goals": 25, "assists": 15, "xa": 15, "dribbles": 15, "npxg": 10, "big_chances_created": 10,
        "recoveries": 5, "duel_rate": 5,
    }},
    "AM": {None: {
        "goals": 25, "assists": 20, "xa": 15, "npxg": 10, "big_chances_created": 10,
        "key_passes": 10, "dribbles": 5, "recoveries": 5,
    }},
    "CM": {
        "Organizador": {
            "final_third_share": 20, "key_passes": 10, "pass_rate": 5,
            "recoveries": 10, "duel_rate": 10, "tackles": 7.5, "interceptions": 7.5,
            "goals": 10, "assists": 10, "xa": 10,
        },
        "Pivote": {
            "duel_rate": 20, "recoveries": 15, "tackles": 12.5, "interceptions": 12.5,
            "final_third_share": 15, "pass_rate": 10, "goals": 5, "assists": 5, "xa": 5,
        },
    },
    "FB": {
        "Ofensivo": {
            "xa": 15, "assists": 7.5, "goals": 5, "big_chances_created": 5, "key_passes": 5,
            "final_third_share": 10, "crosses_completed": 7.5,
            "recoveries": 12.5, "tackles": 10, "interceptions": 7.5, "duel_rate": 7.5,
            "dribbled_past": 7.5,
        },
        "Defensivo": {
            "tackles": 15, "interceptions": 15, "recoveries": 15, "duel_rate": 15,
            "dribbled_past": 10, "clearances": 5, "final_third_share": 10,
            "xa": 5, "assists": 5, "goals": 5,
        },
    },
    "CB": {
        "Marcador": {
            "duel_rate": 20, "interceptions": 15, "aerials_won": 10, "clearances": 10,
            "shot_blocks": 10, "recoveries": 10, "dribbled_past": 10, "tackles": 5,
            "final_third_share": 5, "pass_rate": 5,
        },
        "Con salida": {
            "final_third_share": 20, "pass_rate": 10, "long_ball_rate": 5,
            "recoveries": 15, "interceptions": 15, "duel_rate": 15, "dribbled_past": 10,
            "clearances": 5, "shot_blocks": 5,
        },
    },
}
BEST_PROFILE_SHARE = {"CM": 1.0, "FB": 0.75, "CB": 0.75}
BALANCED_PROFILE = "Completo"
BALANCED_MARGIN = 5
COMPARED_TOGETHER = {"AM": "W"}
LOWER_IS_BETTER = {"dribbled_past"}

COUNT_COLS = [
    "goals", "npxg", "xa", "assists", "key_passes", "big_chances_created", "dribbles",
    "crosses_completed", "recoveries", "tackles", "interceptions", "clearances", "shot_blocks",
    "aerials_won", "dribbled_past",
]
POSSESSION_COLS = [
    "recoveries", "tackles", "interceptions", "clearances", "shot_blocks", "dribbled_past",
]


def penalty_adjusted_goals(
    goals: pd.Series, xg: pd.Series, npxg: pd.Series, penalties_missed: pd.Series
) -> pd.Series:
    """Goles de un partido con los penaltis a su valor. Los lanzados se deducen del xG que
    aportan, porque la API solo da los fallados."""
    taken = ((xg - npxg) / PENALTY_XG).round()
    scored = taken - penalties_missed
    return goals - (1 - PENALTY_SCORED_VALUE) * scored - PENALTY_MISSED_COST * penalties_missed


def _ratio(part: pd.Series, total: pd.Series) -> pd.Series:
    return part / total.where(total > 0)


def _features(df: pd.DataFrame) -> pd.DataFrame:
    stats = df[COUNT_COLS].astype(float).mul(90 / df["minutes"], axis=0)
    center_back = df["position"] == "CB"
    # Raíz: la corrección a medias. 1 si el rival tiene el 50 % del balón.
    opportunity = (df["minutes"] / df["opponent_possession_minutes"]) ** 0.5
    stats[POSSESSION_COLS] = stats[POSSESSION_COLS].mul(opportunity.where(center_back, 1.0), axis=0)
    stats["duel_rate"] = _ratio(df["duels_won"], df["duels_won"] + df["duels_lost"])
    stats["pass_rate"] = _ratio(df["passes_completed"], df["passes_attempted"])
    stats["long_ball_rate"] = _ratio(df["long_balls_completed"], df["long_balls_attempted"])
    stats["final_third_share"] = _ratio(df["final_third_passes"], df["team_final_third_passes"])
    return stats.astype(float)


def _percentile(score: pd.Series) -> pd.Series:
    return (score.rank() - 0.5) / len(score) * 100


def rate_players(df: pd.DataFrame) -> pd.DataFrame:
    """df: una fila por jugador, temporada y puesto (position), con sus minutos allí (minutes),
    los de toda la temporada (total_minutes) y los totales que usa _features. Devuelve los
    que llegan a MIN_MINUTES en la temporada, con rating, profile y overall_rating."""
    df = df[(df["total_minutes"] >= MIN_MINUTES) & df["position"].isin(PROFILES)].copy()
    rated = []
    for _, group in df.groupby(["season", df["position"].replace(COMPARED_TOGETHER)]):
        stats = _features(group)
        spread = stats.std(ddof=0)
        # sin dato o sin variación en el puesto -> cuenta como la media
        z = ((stats - stats.mean()) / spread.where(spread > 0)).clip(-MAX_Z, MAX_Z).fillna(0)
        z[list(LOWER_IS_BETTER)] *= -1
        shrinkage = group["minutes"] / (group["minutes"] + SHRINKAGE_MINUTES)

        # Todos los puestos que se comparan juntos tienen los mismos perfiles.
        names = list(PROFILES[group["position"].iloc[0]])
        scores = pd.DataFrame(0.0, index=group.index, columns=range(len(names)))
        for position in group["position"].unique():
            rows = group["position"] == position
            for i, name in enumerate(names):
                weights = pd.Series(PROFILES[position][name], dtype=float)
                scores.loc[rows, i] = (z.loc[rows, weights.index] * weights).sum(axis=1) / weights.sum()
        scores = scores.mul(shrinkage, axis=0).apply(_percentile)

        share = BEST_PROFILE_SHARE.get(group["position"].iloc[0], 1.0)
        rating = _percentile(share * scores.max(axis=1) + (1 - share) * scores.min(axis=1))
        profile = scores.idxmax(axis=1).map(dict(enumerate(names))).astype(object)
        if len(names) > 1:
            profile[scores.max(axis=1) - scores.min(axis=1) < BALANCED_MARGIN] = BALANCED_PROFILE
        rated.append(group.assign(rating=rating, profile=profile))
    if not rated:
        return df.assign(rating=np.nan, profile=None, overall_rating=np.nan)

    result = pd.concat(rated)
    keys = [result["player_id"], result["season"]]
    weighted = (result["rating"] * result["minutes"]).groupby(keys).transform("sum")
    return result.assign(overall_rating=weighted / result["minutes"].groupby(keys).transform("sum"))
