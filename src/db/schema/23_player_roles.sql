-- Puesto por partido y estadisticas de la nota de rendimiento por puesto (issue #44, paso 4).
-- Se rellenan desde raw para no volver a descargar los partidos.

ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS formation TEXT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS penalties_missed INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS dribbles INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS dribbled_past INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS big_chances_created INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS final_third_passes INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS crosses_completed INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS aerials_won INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS long_balls_completed INT;
ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS long_balls_attempted INT;

WITH starters AS (
    SELECT DISTINCT ON (r.pitchapi_match_id, s ->> 'player_id')
        r.pitchapi_match_id, s ->> 'player_id' AS pitchapi_player_id,
        r.payload -> side.name ->> 'formation' AS formation
    FROM raw.pitchapi_responses r
    CROSS JOIN (VALUES ('home'), ('away')) AS side(name)
    CROSS JOIN LATERAL jsonb_array_elements(r.payload -> side.name -> 'starters') AS s
    WHERE r.endpoint = 'lineups' AND EXISTS (
        SELECT 1 FROM staging.pitchapi_player_matches pm
        WHERE pm.pitchapi_match_id = r.pitchapi_match_id
            AND pm.lineup_slot IS NOT NULL AND pm.formation IS NULL
    )
    ORDER BY r.pitchapi_match_id, s ->> 'player_id', r.scraped_at DESC
)
UPDATE staging.pitchapi_player_matches pm
SET formation = starters.formation
FROM starters
WHERE pm.formation IS NULL
    AND pm.pitchapi_match_id = starters.pitchapi_match_id
    AND pm.pitchapi_player_id = starters.pitchapi_player_id;

-- La API omite estas estadisticas cuando valen cero.
WITH latest AS (
    SELECT DISTINCT ON (r.pitchapi_match_id) r.pitchapi_match_id, r.payload
    FROM raw.pitchapi_responses r
    WHERE r.endpoint = 'players' AND EXISTS (
        SELECT 1 FROM staging.pitchapi_player_matches pm
        WHERE pm.pitchapi_match_id = r.pitchapi_match_id AND pm.big_chances_created IS NULL
    )
    ORDER BY r.pitchapi_match_id, r.scraped_at DESC
),
values_by_key AS (
    SELECT l.pitchapi_match_id, p -> 'player' ->> 'id' AS pitchapi_player_id,
           s.value ->> 'key' AS key,
           CAST(s.value -> 'stat' ->> 'value' AS NUMERIC) AS value,
           CAST(s.value -> 'stat' ->> 'total' AS NUMERIC) AS total
    FROM latest l
    CROSS JOIN LATERAL jsonb_array_elements(l.payload) AS p
    CROSS JOIN LATERAL jsonb_array_elements(p -> 'stats') AS g
    CROSS JOIN LATERAL jsonb_each(g -> 'stats') AS s
    WHERE s.value ->> 'key' IN (
        'accurate_crosses', 'accurate_passes', 'aerials_won', 'big_chance_created_team_title', 'dribbled_past', 'dribbles_succeeded',
        'long_balls_accurate', 'minutes_played', 'missed_penalty', 'passes_into_final_third'
    )
),
stats AS (
    SELECT pitchapi_match_id, pitchapi_player_id,
           COALESCE(MAX(value) FILTER (WHERE key = 'missed_penalty'), 0) AS penalties_missed,
           COALESCE(MAX(value) FILTER (WHERE key = 'dribbles_succeeded'), 0) AS dribbles,
           COALESCE(MAX(value) FILTER (WHERE key = 'dribbled_past'), 0) AS dribbled_past,
           COALESCE(MAX(value) FILTER (WHERE key = 'big_chance_created_team_title'), 0) AS big_chances_created,
           COALESCE(MAX(value) FILTER (WHERE key = 'passes_into_final_third'), 0) AS final_third_passes,
           COALESCE(MAX(value) FILTER (WHERE key = 'accurate_crosses'), 0) AS crosses_completed,
           COALESCE(MAX(value) FILTER (WHERE key = 'aerials_won'), 0) AS aerials_won,
           COALESCE(MAX(value) FILTER (WHERE key = 'long_balls_accurate'), 0) AS long_balls_completed,
           COALESCE(MAX(total) FILTER (WHERE key = 'long_balls_accurate'), 0) AS long_balls_attempted,
           COALESCE(MAX(value) FILTER (WHERE key = 'accurate_passes'), 0) AS passes_completed,
           COALESCE(MAX(total) FILTER (WHERE key = 'accurate_passes'), 0) AS passes_attempted
    FROM values_by_key
    GROUP BY 1, 2
)
UPDATE staging.pitchapi_player_matches pm
SET penalties_missed = stats.penalties_missed,
    dribbles = stats.dribbles,
    dribbled_past = stats.dribbled_past,
    big_chances_created = stats.big_chances_created,
    final_third_passes = stats.final_third_passes,
    crosses_completed = stats.crosses_completed,
    aerials_won = stats.aerials_won,
    long_balls_completed = stats.long_balls_completed,
    long_balls_attempted = stats.long_balls_attempted,
    passes_completed = stats.passes_completed,
    passes_attempted = stats.passes_attempted
FROM stats
WHERE pm.big_chances_created IS NULL
    AND pm.pitchapi_match_id = stats.pitchapi_match_id
    AND pm.pitchapi_player_id = stats.pitchapi_player_id;

-- Un jugador puede tener nota en dos puestos la misma temporada.
ALTER TABLE marts.player_performance ADD COLUMN IF NOT EXISTS profile TEXT;
ALTER TABLE marts.player_performance ADD COLUMN IF NOT EXISTS overall_rating NUMERIC;
ALTER TABLE marts.player_performance DROP CONSTRAINT IF EXISTS player_performance_player_id_competition_season_key;
ALTER TABLE marts.player_performance DROP CONSTRAINT IF EXISTS player_performance_player_season_position_key;
ALTER TABLE marts.player_performance ADD CONSTRAINT player_performance_player_season_position_key
    UNIQUE (player_id, competition, season, position);
