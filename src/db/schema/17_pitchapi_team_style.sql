-- Metricas de equipo de PitchAPI para el estilo de juego. Sustituyen a deep de Understat.

CREATE TABLE IF NOT EXISTS staging.pitchapi_team_matches (
    id BIGSERIAL PRIMARY KEY,
    pitchapi_match_id TEXT NOT NULL,
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    match_date DATE NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    team TEXT NOT NULL,
    ppda NUMERIC,
    possession NUMERIC,
    field_tilt NUMERIC,
    box_entries INT,
    direct_speed NUMERIC,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (pitchapi_match_id, team)
);

ALTER TABLE core.team_match_stats ADD COLUMN IF NOT EXISTS possession NUMERIC;
ALTER TABLE core.team_match_stats ADD COLUMN IF NOT EXISTS field_tilt NUMERIC;
ALTER TABLE core.team_match_stats ADD COLUMN IF NOT EXISTS box_entries INT;
ALTER TABLE core.team_match_stats ADD COLUMN IF NOT EXISTS box_entries_allowed INT;
ALTER TABLE core.team_match_stats ADD COLUMN IF NOT EXISTS direct_speed NUMERIC;
