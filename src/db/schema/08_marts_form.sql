-- Forma reciente = suma de los últimos 5 deltas de Elo (mismo concepto que el ranking,
-- pero mirando sólo una ventana corta en vez de toda la temporada).
-- "De la semana" = mejores deltas de un único partido dentro de los últimos 7 días
-- respecto al partido más reciente que haya en la tabla (no es necesariamente domingo a
-- domingo, es una ventana relativa a los datos que tengamos).

--
-- La forma solo mira la temporada en curso (issue #24): sin ese limite, los equipos ya
-- descendidos salian con partidos de hace anos. En las primeras jornadas hay menos de 5
-- partidos (matches_considered). La de un jugador se mide en los ultimos 5 partidos de su
-- equipo, no en los ultimos 5 que jugo el: quien no juega no suma, y asi no aparece un
-- lesionado por lo que hizo hace meses.

CREATE OR REPLACE VIEW marts.club_form AS
WITH current_season AS (
    SELECT DISTINCT ON (m.competition) m.competition, m.season
    FROM marts.club_elo_history h JOIN core.matches m ON m.id = h.match_id
    ORDER BY m.competition, m.match_date DESC
)
SELECT team_id, SUM(delta) AS form_score, COUNT(*) AS matches_considered, MAX(match_date) AS as_of
FROM (
    SELECT h.team_id, h.match_date, h.delta,
           ROW_NUMBER() OVER (PARTITION BY h.team_id ORDER BY h.match_date DESC, h.id DESC) AS rn
    FROM marts.club_elo_history h
    JOIN core.matches m ON m.id = h.match_id
    JOIN current_season c ON c.competition = m.competition AND c.season = m.season
) recent
WHERE rn <= 5
GROUP BY team_id;

CREATE OR REPLACE VIEW marts.player_form AS
WITH current_season AS (
    SELECT DISTINCT ON (m.competition) m.competition, m.season
    FROM marts.club_elo_history h JOIN core.matches m ON m.id = h.match_id
    ORDER BY m.competition, m.match_date DESC
),
team_matches AS (
    SELECT h.team_id, h.match_id,
           ROW_NUMBER() OVER (PARTITION BY h.team_id ORDER BY h.match_date DESC, h.id DESC) AS rn
    FROM marts.club_elo_history h
    JOIN core.matches m ON m.id = h.match_id
    JOIN current_season c ON c.competition = m.competition AND c.season = m.season
)
SELECT peh.player_id, SUM(peh.delta) AS form_score, COUNT(*) AS matches_considered,
       MAX(peh.match_date) AS as_of
FROM team_matches tm
JOIN core.player_match_stats pms ON pms.match_id = tm.match_id AND pms.team_id = tm.team_id
JOIN marts.player_elo_history peh ON peh.match_id = pms.match_id AND peh.player_id = pms.player_id
WHERE tm.rn <= 5
GROUP BY peh.player_id;

CREATE OR REPLACE VIEW marts.club_week_best AS
WITH latest AS (SELECT MAX(match_date) AS max_date FROM marts.club_elo_history)
SELECT ceh.team_id, ceh.match_id, ceh.match_date, ceh.delta
FROM marts.club_elo_history ceh, latest
WHERE ceh.match_date >= latest.max_date - INTERVAL '6 days'
ORDER BY ceh.delta DESC;

CREATE OR REPLACE VIEW marts.player_week_best AS
WITH latest AS (SELECT MAX(match_date) AS max_date FROM marts.player_elo_history)
SELECT peh.player_id, peh.match_id, peh.match_date, peh.delta
FROM marts.player_elo_history peh, latest
WHERE peh.match_date >= latest.max_date - INTERVAL '6 days'
ORDER BY peh.delta DESC;
