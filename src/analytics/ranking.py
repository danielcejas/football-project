"""Ranking Elo de clubes y jugadores. Funciones puras, sin dependencia de la base de datos,
para poder testear la fórmula con datos sintéticos antes de aplicarla a datos reales.

Auditoría de los parámetros del Elo de clubes (issue #20), con datos reales de las 3
temporadas de La Liga: con K=20, home_advantage=100 y el multiplicador de diferencia de
goles del World Football Elo, el orden final de las 3 temporadas coincide con la realidad
(Real Madrid campeón 2023/24, Barcelona campeón 2024/25 y 2025/26 -- ambos en el puesto 1
del ranking Elo al final de su temporada), y los equipos descendidos esa temporada
(Cádiz/Almería/Granada en 2023/24, Las Palmas/Valladolid en 2024/25) terminan siempre
entre los últimos. El rango de ratings de una temporada completa es de ~500 puntos
(bottom ~1280-1400, top ~1720-1780), un spread razonable para 20 equipos. No se ha
encontrado ninguna anomalía que justifique tocar estas constantes.
"""

DEFAULT_K = 20.0
DEFAULT_HOME_ADVANTAGE = 100.0
DEFAULT_PLAYER_K = 16.0
DEFAULT_PLAYER_BONUS_WEIGHT = 8.0
DEFAULT_BASE_RATING = 1500.0
DEFAULT_REGRESSION_FACTOR = 0.75


def seed_rating(
    previous_rating: float,
    base_rating: float = DEFAULT_BASE_RATING,
    regression_factor: float = DEFAULT_REGRESSION_FACTOR,
) -> float:
    """Rating inicial de una temporada nueva a partir del rating final de la anterior.

    Aplica una regresion leve a la media (`regression_factor` < 1) en vez de heredar el
    rating tal cual: los cambios de plantilla en el mercado de verano hacen que la fuerza
    real de un equipo/jugador no sea identica a como termino la temporada pasada, pero
    resetear a `base_rating` del todo (regression_factor=0) perderia toda la señal
    acumulada. `regression_factor=1.0` hereda el rating sin ningun ajuste.
    """
    return base_rating + regression_factor * (previous_rating - base_rating)


def expected_score(rating_a: float, rating_b: float, rating_a_adjustment: float = 0.0) -> float:
    """Probabilidad esperada de que 'a' gane (un empate cuenta como 0.5), Elo clásico."""
    return 1 / (1 + 10 ** (-((rating_a + rating_a_adjustment) - rating_b) / 400))


def _goal_diff_multiplier(goal_diff: int) -> float:
    """Multiplicador por diferencia de goles, como en el World Football Elo Ratings:
    una goleada mueve más el rating que una victoria mínima."""
    goal_diff = abs(goal_diff)
    if goal_diff <= 1:
        return 1.0
    if goal_diff == 2:
        return 1.5
    return (11 + goal_diff) / 8


def club_elo_update(
    home_rating: float,
    away_rating: float,
    home_goals: int,
    away_goals: int,
    k: float = DEFAULT_K,
    home_advantage: float = DEFAULT_HOME_ADVANTAGE,
) -> tuple[float, float, float, float]:
    """Devuelve (home_rating_after, away_rating_after, home_delta, away_delta)."""
    expected_home = expected_score(home_rating, away_rating, rating_a_adjustment=home_advantage)

    if home_goals > away_goals:
        actual_home = 1.0
    elif home_goals == away_goals:
        actual_home = 0.5
    else:
        actual_home = 0.0

    multiplier = _goal_diff_multiplier(home_goals - away_goals)
    home_delta = k * multiplier * (actual_home - expected_home)
    away_delta = -home_delta

    return home_rating + home_delta, away_rating + away_delta, home_delta, away_delta


def goal_contributions(goals, assists, xg, xa) -> tuple[float, float]:
    """(goles + asistencias, lo esperado) de un jugador en un partido, para player_elo_update.

    Se compara con el xG completo, no con el npxG (issue #39): los goles incluyen los de
    penalti, y sin su xG cada uno contaba como un gol entero por encima de lo esperado.
    Así marcar un penalti suma unos 0,2 goles y fallarlo resta unos 0,8.
    """
    return (goals or 0) + (assists or 0), float(xg or 0) + float(xa or 0)


def player_elo_update(
    rating: float,
    minutes: float,
    team_actual: float,
    team_expected: float,
    goal_contribution: float,
    expected_goal_contribution: float,
    k: float = DEFAULT_PLAYER_K,
    bonus_weight: float = DEFAULT_PLAYER_BONUS_WEIGHT,
) -> tuple[float, float]:
    """Devuelve (rating_after, delta).

    Dos componentes, AMBOS ponderados por minutos jugados:
    - team_component: recompensa formar parte de un resultado mejor de lo esperado
      (mismos team_actual/team_expected que en club_elo_update).
    - performance_component: recompensa rendir por encima de las métricas subyacentes
      (goles+asistencias por encima de xG+xA, ver goal_contributions).

    Auditoría (issue #21): antes performance_component NO se ponderaba por minutos, con
    el argumento de que ya es un total del partido. Con datos reales esto producía
    deltas desproporcionados para suplentes con muestras minúsculas -- ej. un jugador que
    entra 8-11 minutos y anota gol+asistencia (sobre un xG+xA de apenas ~0.1-0.2)
    recibía un delta de +15, equivalente al de una actuación completa de 90' realmente
    sobresaliente. Un gol suelto en una muestra tan pequeña es sobre todo ruido, no señal
    fiable de calidad -- se pondera igual que team_component para que un cameo corto no
    mueva el rating tanto como un partido completo.
    """
    minutes_weight = min(minutes / 90, 1.0) if minutes else 0.0
    team_component = k * minutes_weight * (team_actual - team_expected)
    performance_component = bonus_weight * minutes_weight * (goal_contribution - expected_goal_contribution)
    delta = team_component + performance_component
    return rating + delta, delta
