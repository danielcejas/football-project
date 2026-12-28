-- Parte del ataque de su equipo que genera cada jugador (issue #44, paso 2).

ALTER TABLE marts.player_performance ADD COLUMN IF NOT EXISTS attack_share NUMERIC;
COMMENT ON COLUMN marts.player_performance.attack_share IS
    'Porcentaje del npxG + xA de su equipo, en los minutos que jugo';
