-- football-data.co.uk como fuente de resultados (issue #36). Understat dejo de servir
-- datos en noviembre de 2026 y era la unica fuente de core.matches.

CREATE TABLE IF NOT EXISTS raw.football_data_files (
    id BIGSERIAL PRIMARY KEY,
    url TEXT NOT NULL,
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    scraped_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    csv TEXT NOT NULL
);

-- xG solo viene informado desde 2026/27; en temporadas anteriores queda a NULL.
CREATE TABLE IF NOT EXISTS staging.football_data_matches (
    id BIGSERIAL PRIMARY KEY,
    raw_file_id BIGINT REFERENCES raw.football_data_files(id),
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    match_date DATE NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    home_goals INT NOT NULL,
    away_goals INT NOT NULL,
    home_xg NUMERIC,
    away_xg NUMERIC,
    home_shots INT,
    away_shots INT,
    home_shots_on_target INT,
    away_shots_on_target INT,
    home_corners INT,
    away_corners INT,
    home_fouls INT,
    away_fouls INT,
    home_yellow_cards INT,
    away_yellow_cards INT,
    home_red_cards INT,
    away_red_cards INT,
    UNIQUE (competition, season, home_team, away_team)
);

-- Un partido se identifica por competicion, temporada, local y visitante, para que varias
-- fuentes compartan fila. Vale para ligas a doble vuelta; una copa donde se repita el mismo
-- cruce en el mismo campo necesitara otra clave (issue #31).
ALTER TABLE core.matches ALTER COLUMN understat_match_id DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_matches_fixture
    ON core.matches (competition, season, home_team_id, away_team_id);
