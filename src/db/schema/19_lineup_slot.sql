-- Hueco de cada titular en la formacion, para separar laterales y centrales (issue #44).
-- Se rellena desde raw.pitchapi_responses para no volver a descargar los partidos.

ALTER TABLE staging.pitchapi_player_matches ADD COLUMN IF NOT EXISTS lineup_slot INT;

WITH starters AS (
    SELECT DISTINCT ON (r.pitchapi_match_id, s ->> 'player_id')
        r.pitchapi_match_id,
        s ->> 'player_id' AS pitchapi_player_id,
        CAST(s ->> 'position_id' AS INT) AS slot
    FROM raw.pitchapi_responses r
    CROSS JOIN LATERAL jsonb_array_elements(
        (r.payload -> 'home' -> 'starters') || (r.payload -> 'away' -> 'starters')
    ) AS s
    WHERE r.endpoint = 'lineups'
    ORDER BY r.pitchapi_match_id, s ->> 'player_id', r.scraped_at DESC
)
UPDATE staging.pitchapi_player_matches pm
SET lineup_slot = starters.slot
FROM starters
WHERE pm.lineup_slot IS NULL
    AND pm.pitchapi_match_id = starters.pitchapi_match_id
    AND pm.pitchapi_player_id = starters.pitchapi_player_id;
