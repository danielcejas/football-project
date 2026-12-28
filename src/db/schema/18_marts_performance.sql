-- Nota de rendimiento por posicion (src/analytics/performance.py).

CREATE TABLE IF NOT EXISTS marts.player_performance (
    id BIGSERIAL PRIMARY KEY,
    player_id BIGINT NOT NULL REFERENCES core.players(id),
    competition TEXT NOT NULL,
    season TEXT NOT NULL,
    team_id BIGINT NOT NULL REFERENCES core.teams(id),
    position TEXT NOT NULL,
    minutes INT NOT NULL,
    rating NUMERIC NOT NULL,            -- percentil 0-100 dentro de su posicion y temporada
    computed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (player_id, competition, season)
);
