-- Estadisticas de porteros (issue #44, paso 3). No tienen nota de rendimiento: ver
-- src/analytics/performance.py. Se rellenan desde raw para no volver a descargar los partidos.

ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS sweeper_actions INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS high_claims INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS passes_completed INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS passes_attempted INT;

WITH latest AS (
    SELECT DISTINCT ON (r.pitchapi_match_id) r.pitchapi_match_id, r.payload
    FROM raw.pitchapi_responses r
    WHERE r.endpoint = 'players' AND EXISTS (
        SELECT 1 FROM staging.pitchapi_player_matches pm
        WHERE pm.pitchapi_match_id = r.pitchapi_match_id
            AND pm.position = 'GK' AND pm.passes_attempted IS NULL
    )
    ORDER BY r.pitchapi_match_id, r.scraped_at DESC
),
stats AS (
    SELECT l.pitchapi_match_id, p -> 'player' ->> 'id' AS pitchapi_player_id,
           MAX(CAST(s.value -> 'stat' ->> 'value' AS NUMERIC)) FILTER (WHERE s.value ->> 'key' = 'keeper_sweeper') AS sweeper_actions,
           MAX(CAST(s.value -> 'stat' ->> 'value' AS NUMERIC)) FILTER (WHERE s.value ->> 'key' = 'keeper_high_claim') AS high_claims,
           MAX(CAST(s.value -> 'stat' ->> 'value' AS NUMERIC)) FILTER (WHERE s.value ->> 'key' = 'accurate_passes') AS passes_completed,
           MAX(CAST(s.value -> 'stat' ->> 'total' AS NUMERIC)) FILTER (WHERE s.value ->> 'key' = 'accurate_passes') AS passes_attempted
    FROM latest l
    CROSS JOIN LATERAL jsonb_array_elements(l.payload) AS p
    CROSS JOIN LATERAL jsonb_array_elements(p -> 'stats') AS g
    CROSS JOIN LATERAL jsonb_each(g -> 'stats') AS s
    WHERE s.value ->> 'key' IN ('keeper_sweeper', 'keeper_high_claim', 'accurate_passes')
    GROUP BY 1, 2
)
UPDATE staging.pitchapi_player_matches pm
SET sweeper_actions = stats.sweeper_actions,
    high_claims = stats.high_claims,
    passes_completed = stats.passes_completed,
    passes_attempted = stats.passes_attempted
FROM stats
WHERE pm.position = 'GK' AND pm.passes_attempted IS NULL
    AND pm.pitchapi_match_id = stats.pitchapi_match_id
    AND pm.pitchapi_player_id = stats.pitchapi_player_id;

CREATE OR REPLACE VIEW marts.goalkeeper_stats AS
SELECT p.id AS player_id, s.competition, s.season,
       (array_agg(t.id ORDER BY s.match_date DESC))[1] AS team_id,
       SUM(s.minutes) AS minutes,
       SUM(s.goals_prevented) AS goals_prevented,
       100.0 * SUM(s.saves) / NULLIF(SUM(COALESCE(s.saves, 0) + COALESCE(s.goals_conceded, 0)), 0) AS save_pct,
       90.0 * COALESCE(SUM(s.sweeper_actions), 0) / SUM(s.minutes) AS sweeper_actions_90,
       90.0 * COALESCE(SUM(s.high_claims), 0) / SUM(s.minutes) AS high_claims_90,
       100.0 * SUM(s.passes_completed) / NULLIF(SUM(s.passes_attempted), 0) AS pass_pct
FROM staging.pitchapi_player_matches s
JOIN core.players p ON p.pitchapi_player_id = s.pitchapi_player_id
JOIN core.teams t ON t.canonical_name = s.team
WHERE s.position = 'GK'
GROUP BY p.id, s.competition, s.season;
