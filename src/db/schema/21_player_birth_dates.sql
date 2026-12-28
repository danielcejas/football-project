-- Edad de los jugadores (issue #46). La fecha va en core.players.birth_date.

ALTER TABLE core.players ADD COLUMN IF NOT EXISTS birth_date_source TEXT;
