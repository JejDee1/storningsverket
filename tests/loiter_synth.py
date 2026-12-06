"""Synthetic ADS-B tracks for the v0.6.0 loiter section (tanker racetrack, SIGINT orbit, MPA search...)."""
from __future__ import annotations

import math
from datetime import datetime, timezone

DAY = "2026-12-03"
KM_LAT = 110.57


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def t0(hhmm: str) -> float:
    return datetime.strptime(f"{DAY}T{hhmm}", "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).timestamp()


def _row(icao, t, lat, lon, alt, *, flight=None, ac_type=None, db_flags=None, operator=None):
    return {"ts": _iso(t), "icao": icao, "source": "synt", "msg_type": "adsb_icao", "flight": flight, "lat": lat, "lon": lon,
            "alt_baro": alt, "nic": 8, "nac_p": 9, "sil": 3, "degraded": 0, "low_nic": 0, "low_nacp": 0,
            "integrity_unknown": 0, "excluded_reason": None, "ac_type": ac_type, "db_flags": db_flags, "operator": operator}


def _walk(icao, start, lat0, lon0, minutes, step_fn, alt, **kw):
    """step_fn(minute) -> (x_km, y_km) offset from (lat0, lon0)."""
    kx = 111.32 * math.cos(math.radians(lat0))
    out = []
    for m in range(int(minutes) + 1):
        x, y = step_fn(m)
        out.append(_row(icao, start + m * 60, lat0 + y / KM_LAT, lon0 + x / kx, alt(m) if callable(alt) else alt, **kw))
    return out


def racetrack(leg_km=110.0, speed_kmmin=13.0, turn_r=12.0):
    """Closed racetrack (two straight legs E/W joined by half circles) as a function of minute."""
    per = 2 * leg_km + 2 * math.pi * turn_r

    def f(m):
        s = (m * speed_kmmin) % per
        if s < leg_km:
            return (-leg_km / 2 + s, 0.0)
        s -= leg_km
        if s < math.pi * turn_r:
            a = s / turn_r
            return (leg_km / 2 + turn_r * math.sin(a), turn_r - turn_r * math.cos(a))
        s -= math.pi * turn_r
        if s < leg_km:
            return (leg_km / 2 - s, 2 * turn_r)
        s -= leg_km
        a = s / turn_r
        return (-leg_km / 2 - turn_r * math.sin(a), turn_r + turn_r * math.cos(a))
    return f


def orbit(r=40.0, speed_kmmin=12.0):
    return lambda m: (r * math.sin(m * speed_kmmin / r), r * math.cos(m * speed_kmmin / r))


def ladder(leg_km=28.0, speed_kmmin=7.0, spacing=6.0):
    """Creeping-line search: legs N/S, stepping east."""
    def f(m):
        s = m * speed_kmmin
        cyc = leg_km + spacing
        k, r = divmod(s, cyc)
        k = int(k)
        y0 = 0.0 if k % 2 == 0 else leg_km
        if r < leg_km:
            y = y0 + (r if k % 2 == 0 else -r)
            return (k * spacing, y)
        return (k * spacing + (r - leg_km), leg_km if k % 2 == 0 else 0.0)
    return f


def scenario() -> list[dict]:
    rows = []
    # 1) KC-135 tanker racetrack over Gotland, FL280, 2 h
    rows += _walk("ae01a1", t0("08:00"), 57.3, 19.6, 120, racetrack(), 28000, flight="LAGR223", ac_type="K35R", db_flags=1)
    # 2) RC-135 orbit off Kaliningrad, FL310, 90 min
    rows += _walk("ae01b2", t0("10:00"), 55.4, 19.2, 90, orbit(), 31000, flight="JAKE11", ac_type="R135", db_flags=1)
    # 3) P-8 low creeping-line search south of Öland, 1500 ft, 75 min
    rows += _walk("ae01c3", t0("12:00"), 55.9, 16.9, 75, ladder(), 1500, flight="PELIC71", ac_type="P8", db_flags=1)
    # 4) unlisted military type (C-17) in a high racetrack, 60 min -> pattern-only assessment
    rows += _walk("ae01d4", t0("14:00"), 58.2, 21.0, 60, racetrack(80.0, 12.0, 10.0), 25000, flight="RCH455", ac_type="C17", db_flags=1)
    # negatives
    rows += _walk("ae01e5", t0("09:00"), 56.0, 14.0, 120, lambda m: (m * 13.0, 0.0), 30000, flight="LAGR224", ac_type="K35R", db_flags=1)
    rows += _walk("4a0001", t0("11:00"), 59.6, 17.9, 40, orbit(8.0, 7.0), 9000, flight="SAS123", ac_type="A20N", db_flags=0)
    rows += _walk("ae01f6", t0("15:00"), 55.9, 16.9, 20, ladder(), 1500, flight="PELIC72", ac_type="P8", db_flags=1)
    rows += _walk("4a0002", t0("16:00"), 58.0, 15.0, 60, racetrack(60.0, 14.0, 8.0), 20000, flight="SVF045", ac_type="EUFI", db_flags=1)
    rows += _walk("4a0003", t0("17:00"), 58.0, 17.0, 60, orbit(), 41000, flight="N650GA", ac_type="GLF5", db_flags=0)
    rows += _walk("4a0004", t0("18:00"), 56.266, 15.265, 45, orbit(5.0, 5.0), 1000, flight="SVF84", ac_type="C30J", db_flags=1)  # circuits at an airfield
    return rows
