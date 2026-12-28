"""Puesto de cada jugador, partido a partido, según la alineación inicial (issue #44).

- El puesto de un partido sale del hueco en la formación y del dibujo: el jugador de banda es
  extremo en un 4-4-2 y carrilero (lateral) en un 3-4-3.
- El puesto principal es donde ha jugado más minutos como titular.
- Otro puesto cuenta aparte si suma al menos un tercio de sus minutos (SECOND_ROLE_SHARE).
- Lo demás se suma al puesto principal: los partidos sueltos en otro sitio y los que empezó
  de suplente, porque la API no dice dónde entró.

No se ven los cambios de posición durante el partido.
"""

import pandas as pd

SECOND_ROLE_SHARE = 1 / 3


def match_role(slot: int | None, formation: str | None) -> str | None:
    """GK, CB central, FB lateral o carrilero, CM mediocentro, AM mediapunta, W extremo o
    ST delantero. None si no fue titular."""
    if pd.isna(slot):
        return None
    slot = int(slot)
    formation = formation or ""
    if slot < 20:
        return "GK"
    if 33 <= slot <= 37:
        return "CB"
    if slot < 60 or slot in (62, 68):
        return "FB"
    if slot in (71, 72, 78, 79):
        # con tres centrales, la banda es del carrilero (en un 5-4-1 ya hay carrileros)
        return "FB" if formation.startswith("3") else "W"
    if slot in (82, 83, 87, 88, 103, 107):
        return "W"
    if slot in (85, 95) or (slot in (84, 86) and formation.startswith("3-4-2")):
        return "AM"
    return "ST" if slot >= 104 else "CM"


def assign_roles(matches: pd.DataFrame) -> pd.Series:
    """matches: una fila por jugador y partido de player_id, season, minutes, lineup_slot y
    formation. Devuelve el puesto al que se apunta cada partido; None en todos los de quien
    nunca ha sido titular esa temporada."""
    role = pd.Series(
        [match_role(s, f) for s, f in zip(matches["lineup_slot"], matches["formation"])],
        index=matches.index, dtype=object,
    )
    keys = [matches["player_id"], matches["season"]]
    by_role = matches["minutes"].groupby([*keys, role]).sum()
    main = by_role.groupby(level=[0, 1]).idxmax().map(lambda key: key[2]).to_dict()
    total = matches["minutes"].groupby(keys).sum().to_dict()
    by_role = by_role.to_dict()

    def assigned(player_id, season, match_role):
        minutes = by_role.get((player_id, season, match_role), 0)
        if match_role and minutes >= SECOND_ROLE_SHARE * total[player_id, season]:
            return match_role
        return main.get((player_id, season))

    return pd.Series(
        [assigned(*key) for key in zip(matches["player_id"], matches["season"], role)],
        index=matches.index, dtype=object,
    )
