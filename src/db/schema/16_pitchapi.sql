-- PitchAPI como fuente de estadisticas de jugadores por partido, en lugar de Understat.

CREATE TABLE IF NOT EXISTS raw.pitchapi_responses (
    id BIGSERIAL PRIMARY KEY,
    endpoint TEXT NOT NULL,             -- 'players', 'lineups'
    pitchapi_match_id TEXT NOT NULL,
    scraped_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.pitchapi_player_matches (
    id BIGSERIAL PRIMARY KEY,
    pitchapi_match_id TEXT NOT NULL,
    pitchapi_player_id TEXT NOT NULL,
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    match_date DATE NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    team TEXT NOT NULL,
    player_name TEXT NOT NULL,
    position TEXT,                      -- GK, D, M o F
    minutes INT NOT NULL,
    goals INT NOT NULL,
    assists INT NOT NULL,
    shots INT NOT NULL,
    key_passes INT NOT NULL,
    xg NUMERIC NOT NULL,
    xa NUMERIC NOT NULL,
    npxg NUMERIC NOT NULL,
    tackles INT,
    interceptions INT,
    clearances INT,
    shot_blocks INT,
    recoveries INT,
    duels_won INT,
    duels_lost INT,
    saves INT,                          -- solo porteros
    goals_conceded INT,
    goals_prevented NUMERIC,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (pitchapi_match_id, pitchapi_player_id)
);

ALTER TABLE core.players ADD COLUMN IF NOT EXISTS pitchapi_player_id TEXT UNIQUE;
