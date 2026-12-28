"""Dashboard mínimo: rankings Elo de clubes y jugadores de La Liga,
calculados en src/analytics/compute_rankings.py y guardados en marts.*"""

import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db.connection import get_engine

BLUE = "#2a78d6"
AQUA = "#1baf7a"

# Los porteros no tienen nota (ver src/analytics/performance.py).
POSITIONS = {
    "ST": "Delanteros", "W": "Extremos", "AM": "Mediapuntas", "CM": "Mediocentros",
    "FB": "Laterales", "CB": "Centrales",
}
POSITION_SINGULAR = {
    "ST": "Delantero", "W": "Extremo", "AM": "Mediapunta", "CM": "Mediocentro",
    "FB": "Lateral", "CB": "Central",
}
ALL_POSITIONS = "ALL"
MAX_PROSPECT_AGE = 21


def season_label(season: str) -> str:
    """'2025' (el año de inicio, como se guarda en la base de datos) -> '2025/2026' (como
    se conoce la temporada realmente) para mostrar en la UI."""
    return f"{season}/{int(season) + 1}"

st.set_page_config(page_title="Football Analytics — La Liga", layout="centered")


@st.cache_data(ttl=600)
def load_available_seasons() -> list[str]:
    query = "SELECT DISTINCT season FROM core.matches WHERE competition = 'La_liga' ORDER BY season DESC"
    return pd.read_sql(query, get_engine())["season"].tolist()


@st.cache_data(ttl=600)
def load_club_rankings(season: str) -> pd.DataFrame:
    """Elo de cada equipo al final (o al momento mas reciente disponible) de la
    temporada elegida -- antes se tomaba el ultimo partido de cada equipo en TODA su
    historia, mezclando equipos ya descendidos con la temporada vigente (issue #20)."""
    query = """
        WITH latest AS (
            SELECT DISTINCT ON (ceh.team_id) ceh.team_id, ceh.elo_after AS elo_rating, ceh.match_date
            FROM marts.club_elo_history ceh
            JOIN core.matches m ON m.id = ceh.match_id
            WHERE m.competition = 'La_liga' AND m.season = :season
            ORDER BY ceh.team_id, ceh.match_date DESC, ceh.id DESC
        )
        SELECT t.canonical_name AS team, latest.elo_rating, latest.match_date
        FROM latest
        JOIN core.teams t ON t.id = latest.team_id
        ORDER BY latest.elo_rating DESC
    """
    return pd.read_sql(text(query), get_engine(), params={"season": season})


@st.cache_data(ttl=600)
def load_player_rankings(season: str, limit: int = 20) -> pd.DataFrame:
    """Elo de cada jugador al final (o al momento mas reciente disponible) de la
    temporada elegida -- antes se tomaba el ultimo partido de cada jugador en TODA su
    historia, mezclando jugadores que ya no juegan en La Liga (retirados, transferidos)
    con la temporada vigente (issue #21)."""
    query = """
        WITH latest AS (
            SELECT DISTINCT ON (peh.player_id) peh.player_id, peh.elo_after AS elo_rating, peh.match_date
            FROM marts.player_elo_history peh
            JOIN core.matches m ON m.id = peh.match_id
            WHERE m.competition = 'La_liga' AND m.season = :season
            ORDER BY peh.player_id, peh.match_date DESC, peh.id DESC
        )
        SELECT p.canonical_name AS player, latest.elo_rating, latest.match_date
        FROM latest
        JOIN core.players p ON p.id = latest.player_id
        ORDER BY latest.elo_rating DESC
        LIMIT :limit
    """
    return pd.read_sql(text(query), get_engine(), params={"season": season, "limit": limit})


@st.cache_data(ttl=600)
def load_performance_seasons() -> list[str]:
    query = "SELECT DISTINCT season FROM marts.player_performance WHERE competition = 'La_liga' ORDER BY season DESC"
    return pd.read_sql(query, get_engine())["season"].tolist()


@st.cache_data(ttl=600)
def load_player_performance(season: str) -> pd.DataFrame:
    """Una fila por jugador y puesto."""
    query = """
        SELECT pp.player_id, p.canonical_name AS player, t.canonical_name AS team, pp.position,
               pp.profile, pp.minutes, pp.rating::float AS rating,
               pp.overall_rating::float AS overall_rating, pp.attack_share::float AS attack_share,
               EXTRACT(YEAR FROM AGE(LEAST(CURRENT_DATE, make_date(pp.season::int, 12, 31)),
                                     p.birth_date))::int AS age
        FROM marts.player_performance pp
        JOIN core.players p ON p.id = pp.player_id
        JOIN core.teams t ON t.id = pp.team_id
        WHERE pp.competition = 'La_liga' AND pp.season = :season
        ORDER BY pp.rating DESC
    """
    return pd.read_sql(text(query), get_engine(), params={"season": season})


def one_row_per_player(performance: pd.DataFrame) -> pd.DataFrame:
    """Junta los puestos de cada jugador, empezando por el que más juega, con su nota global."""
    df = performance.sort_values("minutes", ascending=False)
    df = df.assign(position=df["position"].map(POSITION_SINGULAR))
    return (
        df.groupby("player_id")
        .agg(
            player=("player", "first"), age=("age", "first"), position=("position", " / ".join),
            team=("team", "first"), minutes=("minutes", "sum"),
            overall_rating=("overall_rating", "first"),
        )
        .sort_values("overall_rating", ascending=False)
    )


@st.cache_data(ttl=600)
def load_goalkeepers(season: str) -> pd.DataFrame:
    query = """
        SELECT p.canonical_name AS player,
               EXTRACT(YEAR FROM AGE(LEAST(CURRENT_DATE, make_date(g.season::int, 12, 31)),
                                     p.birth_date))::int AS age,
               t.canonical_name AS team, g.minutes, g.save_pct::float AS save_pct,
               g.goals_prevented::float AS goals_prevented,
               g.sweeper_actions_90::float AS sweeper_actions_90,
               g.high_claims_90::float AS high_claims_90, g.pass_pct::float AS pass_pct
        FROM marts.goalkeeper_stats g
        JOIN core.players p ON p.id = g.player_id
        JOIN core.teams t ON t.id = g.team_id
        WHERE g.competition = 'La_liga' AND g.season = :season AND g.minutes >= 450
        ORDER BY g.minutes DESC, player
    """
    return pd.read_sql(text(query), get_engine(), params={"season": season})


@st.cache_data(ttl=600)
def load_similarity_options() -> pd.DataFrame:
    """Una fila por jugador-temporada disponible en marts.player_similarity (todas
    las temporadas), para elegir la referencia del buscador de parecidos."""
    query = """
        SELECT DISTINCT p.id, p.canonical_name AS player, ps.season
        FROM marts.player_similarity ps
        JOIN core.players p ON p.id = ps.player_id
        ORDER BY player, ps.season DESC
    """
    df = pd.read_sql(query, get_engine())
    df["label"] = df["player"] + " (" + df["season"].map(season_label) + ")"
    return df


@st.cache_data(ttl=600)
def load_similar_players(player_id: int, season: str) -> pd.DataFrame:
    query = """
        SELECT p2.canonical_name AS similar_player, p2.position, ps.similar_season, ps.similarity
        FROM marts.player_similarity ps
        JOIN core.players p2 ON p2.id = ps.similar_player_id
        WHERE ps.player_id = :player_id AND ps.season = :season
        ORDER BY ps.rank
    """
    return pd.read_sql(text(query), get_engine(), params={"player_id": player_id, "season": season})


@st.cache_data(ttl=600)
def load_club_form(limit: int = 20) -> pd.DataFrame:
    query = f"""
        SELECT t.canonical_name AS team, cf.form_score, cf.matches_considered
        FROM marts.club_form cf
        JOIN core.teams t ON t.id = cf.team_id
        ORDER BY cf.form_score DESC
        LIMIT {limit}
    """
    return pd.read_sql(query, get_engine())


@st.cache_data(ttl=600)
def load_player_form(limit: int = 20) -> pd.DataFrame:
    query = f"""
        SELECT p.canonical_name AS player, pf.form_score, pf.matches_considered
        FROM marts.player_form pf
        JOIN core.players p ON p.id = pf.player_id
        ORDER BY pf.form_score DESC
        LIMIT {limit}
    """
    return pd.read_sql(query, get_engine())


@st.cache_data(ttl=600)
def load_club_week_best(limit: int = 10) -> pd.DataFrame:
    # las vistas de marts.* ya vienen ordenadas, pero ese orden no se conserva al pasar
    # por otro JOIN sin repetir el ORDER BY explícitamente en esta consulta
    query = f"""
        SELECT t.canonical_name AS team, ht.canonical_name || ' ' || m.home_score || '-' || m.away_score || ' '
                   || at.canonical_name AS match,
               cwb.match_date, cwb.delta
        FROM marts.club_week_best cwb
        JOIN core.teams t ON t.id = cwb.team_id
        JOIN core.matches m ON m.id = cwb.match_id
        JOIN core.teams ht ON ht.id = m.home_team_id
        JOIN core.teams at ON at.id = m.away_team_id
        ORDER BY cwb.delta DESC
        LIMIT {limit}
    """
    return pd.read_sql(query, get_engine())


@st.cache_data(ttl=600)
def load_player_week_best(limit: int = 10) -> pd.DataFrame:
    query = f"""
        SELECT p.canonical_name AS player, ht.canonical_name || ' ' || m.home_score || '-' || m.away_score || ' '
                   || at.canonical_name AS match,
               pwb.match_date, pwb.delta
        FROM marts.player_week_best pwb
        JOIN core.players p ON p.id = pwb.player_id
        JOIN core.matches m ON m.id = pwb.match_id
        JOIN core.teams ht ON ht.id = m.home_team_id
        JOIN core.teams at ON at.id = m.away_team_id
        ORDER BY pwb.delta DESC
        LIMIT {limit}
    """
    return pd.read_sql(query, get_engine())


@st.cache_data(ttl=600)
def load_team_style_options() -> pd.DataFrame:
    """Una fila por equipo-temporada disponible en marts.team_similarity (todas
    las temporadas), para elegir la referencia del buscador de estilos parecidos."""
    query = """
        SELECT DISTINCT t.id, t.canonical_name AS team, ts.season
        FROM marts.team_similarity ts
        JOIN core.teams t ON t.id = ts.team_id
        ORDER BY team, ts.season DESC
    """
    df = pd.read_sql(query, get_engine())
    df["label"] = df["team"] + " (" + df["season"].map(season_label) + ")"
    return df


@st.cache_data(ttl=600)
def load_similar_teams(team_id: int, season: str) -> pd.DataFrame:
    query = """
        SELECT t2.canonical_name AS similar_team, ts.similar_season, ts.similarity
        FROM marts.team_similarity ts
        JOIN core.teams t2 ON t2.id = ts.similar_team_id
        WHERE ts.team_id = :team_id AND ts.season = :season
        ORDER BY ts.rank
    """
    return pd.read_sql(text(query), get_engine(), params={"team_id": team_id, "season": season})


def show_no_data() -> None:
    st.info("Todavía no hay datos para esta sección.")


def ranking_chart(
    df: pd.DataFrame, category_col: str, color: str, height: int, value_col: str = "elo_rating", x_title: str = "Rating Elo"
) -> alt.Chart:
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4, color=color)
        .encode(
            x=alt.X(f"{value_col}:Q", title=x_title),
            y=alt.Y(f"{category_col}:N", sort="-x", title=None),
            tooltip=[
                alt.Tooltip(f"{category_col}:N", title=category_col.title()),
                alt.Tooltip(f"{value_col}:Q", title=x_title, format=".1f"),
            ],
        )
        .properties(height=height)
    )


st.title("⚽ Football Analytics — La Liga")
st.caption(
    "Rating Elo propio (no oficial): sube o baja tras cada partido según el resultado, "
    "el rival y, para jugadores, su rendimiento individual. Datos: football-data.co.uk y PitchAPI."
)

available_seasons = load_available_seasons()
if not available_seasons:
    st.info("No hay partidos cargados. Ejecuta `python -m src.flows.club_pipeline`.")
    st.stop()

st.header("Ranking de clubes")
st.caption(
    "Elo de cada equipo al final (o al momento más reciente) de la temporada elegida — "
    "no siempre son 20 equipos: en una temporada histórica solo aparecen los que "
    "compitieron esa campaña."
)
club_season = st.selectbox("Temporada", available_seasons, format_func=season_label, key="club_season")
club_df = load_club_rankings(club_season)
st.altair_chart(ranking_chart(club_df, "team", BLUE, height=24 * len(club_df)), use_container_width=True)
with st.expander("Ver tabla"):
    st.dataframe(
        club_df.assign(elo_rating=club_df["elo_rating"].round(1)),
        use_container_width=True,
        hide_index=True,
    )

st.header("Ranking de jugadores (top 20)")
st.caption(
    "Elo de cada jugador al final (o al momento más reciente) de la temporada elegida. Sube "
    "cuando su equipo gana más de lo esperado y cuando él suma más goles y asistencias que "
    "su xG y xA. No mide cuánto produce: para eso está 'Rendimiento por posición'."
)
player_season = st.selectbox("Temporada", available_seasons, format_func=season_label, key="player_season")
player_df = load_player_rankings(player_season)
if player_df.empty:
    show_no_data()
else:
    st.altair_chart(ranking_chart(player_df, "player", AQUA, height=24 * len(player_df)), use_container_width=True)
    with st.expander("Ver tabla"):
        st.dataframe(
            player_df.assign(elo_rating=player_df["elo_rating"].round(1)),
            use_container_width=True,
            hide_index=True,
        )

st.header("Rendimiento por posición")
st.caption(
    "Nota de 0 a 100: en qué percentil está cada jugador frente a los de su puesto esa temporada "
    "(mínimo 450 minutos). El puesto sale de las alineaciones, partido a partido. Quien juega al "
    "menos un tercio de sus minutos en otro sitio aparece también en esa lista, solo con esos "
    "partidos. La nota global junta todos sus puestos según los minutos. Extremos y mediapuntas "
    "se comparan entre sí, cada uno con sus pesos."
)
PERFORMANCE_COLUMN_CONFIG = {
    "player": st.column_config.TextColumn("Jugador"),
    "age": st.column_config.NumberColumn("Edad"),
    "position": st.column_config.TextColumn("Posición"),
    "team": st.column_config.TextColumn("Equipo"),
    "minutes": st.column_config.NumberColumn("Minutos"),
    "profile": st.column_config.TextColumn("Perfil"),
    "rating": st.column_config.ProgressColumn("Nota", min_value=0, max_value=100, format="%.0f"),
    "overall_rating": st.column_config.ProgressColumn("Nota global", min_value=0, max_value=100, format="%.0f"),
    "attack_share": st.column_config.NumberColumn("Parte del ataque", format="%.0f %%"),
}
OVERALL_COLUMNS = ["player", "age", "position", "team", "minutes", "overall_rating"]
performance_seasons = load_performance_seasons()
if not performance_seasons:
    show_no_data()
else:
    perf_col1, perf_col2 = st.columns(2)
    with perf_col1:
        perf_season = st.selectbox(
            "Temporada", performance_seasons, format_func=season_label, key="performance_season"
        )
    with perf_col2:
        perf_position = st.selectbox(
            "Posición", [ALL_POSITIONS, *POSITIONS],
            format_func=lambda p: POSITIONS.get(p, "Todas (nota global)"), key="performance_position",
        )
    performance_df = load_player_performance(perf_season)
    if perf_position == ALL_POSITIONS:
        performance_df = one_row_per_player(performance_df)[OVERALL_COLUMNS]
    else:
        performance_df = performance_df[performance_df["position"] == perf_position]
        columns = ["player", "age", "team", "minutes", "rating", "overall_rating"]
        if perf_position in ("CM", "FB", "CB"):
            columns.insert(4, "profile")
            st.caption(
                "El perfil es el reparto de pesos en el que mejor sale cada jugador. \"Completo\": sale "
                "casi igual de bien en los dos."
            )
        if perf_position in ("ST", "W", "AM", "CM"):
            columns.append("attack_share")
            st.caption(
                "Jugar en un equipo grande ayuda a tener mejor nota. Por eso se muestra también qué "
                "parte del ataque de su equipo (xG sin penaltis + xA) genera cada uno en los minutos "
                "que juega: si todos aportaran igual, sería un 9 %."
            )
        performance_df = performance_df[columns]
    st.dataframe(
        performance_df, use_container_width=True, hide_index=True, column_config=PERFORMANCE_COLUMN_CONFIG
    )

st.header("Porteros")
st.caption(
    "Sin nota, a propósito: las paradas y los goles evitados cuentan lo que ha pasado, pero cambian "
    "tanto de unos partidos a otros que no dicen quién es mejor. Las salidas, los balones "
    "aéreos y el pase sí se repiten, pero describen el estilo, no la calidad. Mínimo 450 "
    "minutos, ordenados por minutos jugados."
)
if not performance_seasons:
    show_no_data()
else:
    goalkeeper_season = st.selectbox(
        "Temporada", performance_seasons, format_func=season_label, key="goalkeeper_season"
    )
    st.dataframe(
        load_goalkeepers(goalkeeper_season),
        use_container_width=True,
        hide_index=True,
        column_config={
            "player": st.column_config.TextColumn("Jugador"),
            "age": st.column_config.NumberColumn("Edad"),
            "team": st.column_config.TextColumn("Equipo"),
            "minutes": st.column_config.NumberColumn("Minutos"),
            "save_pct": st.column_config.NumberColumn("Paradas", format="%.0f %%"),
            "goals_prevented": st.column_config.NumberColumn("Goles evitados", format="%+.1f"),
            "sweeper_actions_90": st.column_config.NumberColumn("Salidas por 90'", format="%.1f"),
            "high_claims_90": st.column_config.NumberColumn("Balones aéreos por 90'", format="%.1f"),
            "pass_pct": st.column_config.NumberColumn("Acierto en el pase", format="%.0f %%"),
        },
    )

st.header("Futuras promesas")
st.caption(
    f"Jugadores de {MAX_PROSPECT_AGE} años o menos con una nota global de 50 o más (mínimo "
    "450 minutos). La edad es la de hoy en la temporada actual y la del 31 de diciembre en las "
    "anteriores. La nota los compara con todos los de su puesto, no solo con los jóvenes."
)
if not performance_seasons:
    show_no_data()
else:
    prospects_season = st.selectbox(
        "Temporada", performance_seasons, format_func=season_label, key="prospects_season"
    )
    prospects = one_row_per_player(load_player_performance(prospects_season))
    prospects = prospects[(prospects["age"] <= MAX_PROSPECT_AGE) & (prospects["overall_rating"] >= 50)]
    st.dataframe(
        prospects[OVERALL_COLUMNS],
        use_container_width=True,
        hide_index=True,
        column_config=PERFORMANCE_COLUMN_CONFIG,
    )

st.header("Jugadores parecidos")
st.caption(
    "Similitud coseno sobre el perfil de producción por 90' (goles, asistencias, xG, xA, "
    "tiros, pases clave), estandarizado — compara estilo de producción, no volumen total. "
    "Busca entre todas las temporadas cargadas: un jugador puede salir parecido a sí mismo en otra "
    "temporada (muestra su evolución) o a otro jugador de cualquier año. Limitado a F/M "
    "porque el perfil solo mira producción ofensiva: un 'parecido' entre defensas o "
    "porteros no sería real."
)
similarity_options = load_similarity_options()
if similarity_options.empty:
    show_no_data()
else:
    selected_label = st.selectbox("Elige un jugador y temporada", similarity_options["label"])
    selected_row = similarity_options.loc[similarity_options["label"] == selected_label].iloc[0]
    similar_df = load_similar_players(int(selected_row["id"]), selected_row["season"])
    st.dataframe(
        similar_df[["similar_player", "position", "similar_season", "similarity"]],
        use_container_width=True,
        hide_index=True,
        column_config={
            "similar_player": st.column_config.TextColumn("Jugador parecido"),
            "position": st.column_config.TextColumn("Posición"),
            "similar_season": st.column_config.TextColumn("Temporada"),
            "similarity": st.column_config.NumberColumn("Similitud", format="%.3f"),
        },
    )

st.header("Equipos que juegan parecido")
st.caption(
    "Similitud coseno sobre el perfil de estilo por partido (xG a favor y en contra, "
    "presión —ppda, más bajo es más agresiva—, posesión, dominio territorial, entradas al "
    "área y velocidad de avance), estandarizado y promediado en la temporada. Busca entre "
    "todas las temporadas cargadas: un equipo puede salir parecido a sí mismo en otro año (identidad de "
    "juego que se mantiene) o a otro equipo de cualquier temporada."
)
team_style_options = load_team_style_options()
if team_style_options.empty:
    show_no_data()
else:
    selected_team_label = st.selectbox("Elige un equipo y temporada", team_style_options["label"])
    selected_team_row = team_style_options.loc[team_style_options["label"] == selected_team_label].iloc[0]
    similar_teams_df = load_similar_teams(int(selected_team_row["id"]), selected_team_row["season"])
    st.dataframe(
        similar_teams_df[["similar_team", "similar_season", "similarity"]],
        use_container_width=True,
        hide_index=True,
        column_config={
            "similar_team": st.column_config.TextColumn("Equipo parecido"),
            "similar_season": st.column_config.TextColumn("Temporada"),
            "similarity": st.column_config.NumberColumn("Similitud", format="%.3f"),
        },
    )

st.header("Forma reciente (últimos 5 partidos)")
st.caption(
    "Cuánto Elo ha ganado o perdido cada equipo en sus últimos 5 partidos de liga de esta "
    "temporada: mide la racha, no el nivel. En jugadores se miran los últimos 5 partidos de "
    "su equipo; los que no jugó no suman."
)
form_col1, form_col2 = st.columns(2)
with form_col1:
    club_form_df = load_club_form()
    st.altair_chart(
        ranking_chart(club_form_df, "team", BLUE, height=22 * len(club_form_df), value_col="form_score", x_title="Forma"),
        use_container_width=True,
    )
with form_col2:
    player_form_df = load_player_form()
    if player_form_df.empty:
        show_no_data()
    else:
        st.altair_chart(
            ranking_chart(player_form_df, "player", AQUA, height=22 * len(player_form_df), value_col="form_score", x_title="Forma"),
            use_container_width=True,
        )

st.header("Mejores de la semana")
st.caption(
    "Quién ha ganado más Elo en un solo partido durante los 7 días que acaban en el último partido "
    "cargado. Los clubes ganan más Elo cuanto más inesperada y amplia es la victoria; los "
    "jugadores, por el resultado de su equipo y por marcar o asistir más que su xG y xA."
)
week_col1, week_col2 = st.columns(2)
WEEK_COLUMN_CONFIG = {
    "match": st.column_config.TextColumn("Partido"),
    "match_date": st.column_config.DateColumn("Fecha"),
    "delta": st.column_config.NumberColumn("Elo ganado", format="%+.1f"),
}
with week_col1:
    st.subheader("Clubes")
    st.dataframe(
        load_club_week_best(),
        use_container_width=True,
        hide_index=True,
        column_config={"team": st.column_config.TextColumn("Equipo"), **WEEK_COLUMN_CONFIG},
    )
with week_col2:
    st.subheader("Jugadores")
    st.dataframe(
        load_player_week_best(),
        use_container_width=True,
        hide_index=True,
        column_config={"player": st.column_config.TextColumn("Jugador"), **WEEK_COLUMN_CONFIG},
    )
