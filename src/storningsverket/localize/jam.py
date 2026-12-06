"""Automatic jammer localization (v0.5.0): radio-horizon fit on NIC transition boundaries.

Idea (Schäfer et al. 2023, simplified): a GNSS jammer on the ground or on a ship can only reach
aircraft that are inside its radio horizon (and inside its power range). Where an aircraft goes
from clean (NIC >= 7) to jammed (NIC < 7, NIC 0 included) or back, it crosses that boundary, so
the boundary points lie on a circle around the jammer whose radius grows with the aircraft's
altitude:

    R(h) = min(4.12 * (sqrt(h_tx) + sqrt(h_aircraft)), R_power)       [km, h in m]

Per rolling window (default 45 min):
1. take ADS-B positions, drop MLAT/TIS-B (excluded) and low aircraft (< 3 000 ft: poor sky view,
   ground effects) and keep one sample per aircraft and 30 s;
2. boundary points = midpoint of consecutive samples where the state changes (gap <= 5 min);
3. cluster the jammed aircraft (DBSCAN, 150 km, >= 3 aircraft) -> one estimate per source;
4. per cluster, grid search the centre and R_power minimising
     boundary residuals^2 + jammed-outside-circle hinge^2 + 0.3 * clean-inside-circle hinge^2;
5. turn the cost surface into a relative likelihood -> 50 %/90 % area + ellipse.
No RSSI/NLS fit is used here (that needs own receivers). Estimates are tracked between runs; a
track whose centre moves steadily (3–35 kn) is marked as a likely moving (ship-borne) source.
This is a simplified model, not a calibrated probability.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

KM_LAT = 110.574
H_TX_M = 30.0                 # assumed antenna height (mast/ship); only sets the small-h part of R
RP_KM = (60.0, 90.0, 130.0, 180.0, 250.0, 350.0, 600.0)
MIN_ALT_FT = 3000.0
EPS_KM = 150.0
MIN_AIRCRAFT = 3
MAX_GAP_S = 300.0
TRUNC2 = 80.0 ** 2            # robust: points of another source cost at most (80 km)^2


def _ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def horizon_km(alt_m: float, h_tx_m: float = H_TX_M) -> float:
    return 4.12 * (math.sqrt(max(0.0, h_tx_m)) + math.sqrt(max(0.0, alt_m)))


def _hav_km(la1: float, lo1: float, la2: float, lo2: float) -> float:
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def window_rows(conn: Any, *, minutes: float = 45.0, now: float | None = None) -> list[dict[str, Any]]:
    now = now or time.time()
    since = _iso(now - minutes * 60)
    rows = conn.execute(
        "SELECT ts, icao, lat, lon, alt_baro, nic, nac_p, degraded, excluded_reason FROM observations "
        "WHERE ts >= ? AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY icao, ts", (since,)).fetchall()
    return [dict(r) for r in rows]


def prepare(rows: list[dict[str, Any]], *, min_alt_ft: float = MIN_ALT_FT) -> dict[str, Any]:
    """Split window rows into jammed / clean samples and clean<->jammed boundary points."""
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    dropped = {"mlat": 0, "low": 0, "no_nic": 0}
    for r in rows:
        if r.get("excluded_reason"):
            dropped["mlat"] += 1
            continue
        alt = r.get("alt_baro")
        if alt is None or float(alt) < min_alt_ft:
            dropped["low"] += 1
            continue
        if r.get("nic") is None:
            dropped["no_nic"] += 1
            continue
        by[str(r["icao"])].append(r)
    jammed: list[dict[str, Any]] = []
    clean: list[dict[str, Any]] = []
    boundary: list[dict[str, Any]] = []
    for icao, lst in by.items():
        lst.sort(key=lambda r: r["ts"])
        prev = None
        last_kept = -1e18
        for r in lst:
            t = _ts(r["ts"])
            bad = int(r["nic"]) < 7
            s = {"icao": icao, "t": t, "lat": float(r["lat"]), "lon": float(r["lon"]),
                 "alt_m": float(r["alt_baro"]) * 0.3048, "bad": bad, "nic": int(r["nic"])}
            if t - last_kept >= 30:
                (jammed if bad else clean).append(s)
                last_kept = t
            if prev is not None and prev["bad"] != bad and t - prev["t"] <= MAX_GAP_S:
                boundary.append({"icao": icao, "t": (t + prev["t"]) / 2, "lat": (s["lat"] + prev["lat"]) / 2,
                                 "lon": (s["lon"] + prev["lon"]) / 2, "alt_m": (s["alt_m"] + prev["alt_m"]) / 2,
                                 "kind": "in" if bad else "out"})
            prev = s
    return {"jammed": jammed, "clean": clean, "boundary": boundary, "dropped": dropped,
            "n_aircraft": len(by), "n_jammed_aircraft": len({s["icao"] for s in jammed})}


def cluster(jammed: list[dict[str, Any]], *, eps_km: float = EPS_KM, min_aircraft: int = MIN_AIRCRAFT) -> list[list[dict[str, Any]]]:
    """DBSCAN on jammed samples (one representative per aircraft and 5 min), core = >= min_aircraft aircraft."""
    reps: list[dict[str, Any]] = []
    seen: dict[tuple[str, int], bool] = {}
    for s in jammed:
        k = (s["icao"], int(s["t"] // 300))
        if k not in seen:
            seen[k] = True
            reps.append(s)
    cell = eps_km / 111.0
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(reps):
        grid[(int(s["lat"] // cell), int(s["lon"] // (cell * 2.2)))].append(i)

    def neigh(i: int) -> list[int]:
        s = reps[i]
        gy, gx = int(s["lat"] // cell), int(s["lon"] // (cell * 2.2))
        out = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for j in grid.get((gy + dy, gx + dx), ()):
                    if _hav_km(s["lat"], s["lon"], reps[j]["lat"], reps[j]["lon"]) <= eps_km:
                        out.append(j)
        return out

    label = [-1] * len(reps)
    cid = 0
    for i in range(len(reps)):
        if label[i] != -1:
            continue
        nb = neigh(i)
        if len({reps[j]["icao"] for j in nb}) < min_aircraft:
            continue
        label[i] = cid
        queue = list(nb)
        while queue:
            j = queue.pop()
            if label[j] == -1:
                label[j] = cid
                nb2 = neigh(j)
                if len({reps[k]["icao"] for k in nb2}) >= min_aircraft:
                    queue.extend(k for k in nb2 if label[k] == -1)
        cid += 1
    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for i, lb in enumerate(label):
        if lb >= 0:
            groups[lb].append(reps[i])
    return sorted(groups.values(), key=len, reverse=True)


def split_wide(groups: list[list[dict[str, Any]]], *, max_radius_km: float = 250.0) -> list[list[dict[str, Any]]]:
    """Widespread jamming chains DBSCAN into one huge cluster over several sources: bisect
    (2-means) any cluster wider than max_radius_km while both halves keep >= MIN_AIRCRAFT aircraft."""
    out: list[list[dict[str, Any]]] = []
    todo = list(groups)
    while todo:
        g = todo.pop()
        la = sum(m["lat"] for m in g) / len(g)
        lo = sum(m["lon"] for m in g) / len(g)
        kx = 111.320 * max(0.2, math.cos(math.radians(la)))
        pts = [((m["lon"] - lo) * kx, (m["lat"] - la) * KM_LAT) for m in g]
        rad = max(math.hypot(x, y) for x, y in pts)
        if rad <= max_radius_km or len({m["icao"] for m in g}) < 2 * MIN_AIRCRAFT:
            out.append(g)
            continue
        # 2-means seeded with the two farthest points
        i0 = max(range(len(pts)), key=lambda i: math.hypot(*pts[i]))
        i1 = max(range(len(pts)), key=lambda i: math.hypot(pts[i][0] - pts[i0][0], pts[i][1] - pts[i0][1]))
        c = [pts[i0], pts[i1]]
        lab = [0] * len(pts)
        for _ in range(12):
            lab = [0 if math.hypot(x - c[0][0], y - c[0][1]) <= math.hypot(x - c[1][0], y - c[1][1]) else 1 for x, y in pts]
            for k in (0, 1):
                mem = [pts[i] for i in range(len(pts)) if lab[i] == k]
                if mem:
                    c[k] = (sum(x for x, _ in mem) / len(mem), sum(y for _, y in mem) / len(mem))
        halves = [[g[i] for i in range(len(g)) if lab[i] == k] for k in (0, 1)]
        if all(len({m["icao"] for m in h}) >= MIN_AIRCRAFT for h in halves):
            todo.extend(halves)
        else:
            out.append(g)
    return sorted(out, key=len, reverse=True)


def merge_close(ests: list[dict[str, Any]], *, km: float = 100.0) -> list[dict[str, Any]]:
    """Estimates of one source from neighbouring clusters: keep the sharpest (smallest 50 % area)."""
    keep: list[dict[str, Any]] = []
    for e in sorted(ests, key=lambda e: (e.get("area_50_km2") or 1e12)):
        twin = next((k for k in keep if _hav_km(e["lat"], e["lon"], k["lat"], k["lon"]) <= km), None)
        if twin is None:
            keep.append(e)
        else:
            twin["n_aircraft"] += e["n_aircraft"]
            twin["merged"] = twin.get("merged", 1) + 1
    return keep


def _thin(lst: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    if len(lst) <= n:
        return lst
    step = len(lst) / n
    return [lst[int(i * step)] for i in range(n)]


def fit_cluster(members: list[dict[str, Any]], boundary: list[dict[str, Any]], jammed: list[dict[str, Any]],
                clean: list[dict[str, Any]], *, step_km: float = 20.0, pad_km: float = 350.0,
                smooth: bool = False) -> dict[str, Any]:
    """smooth=False: v0.5.0 behaviour (best of the fixed RP_KM steps, hard truncation).
    smooth=True (v0.6.0 UTJÄMNAD KARTA): stepless power range per cell (golden-section search between
    the bracketing RP_KM steps), soft (bounded, Cauchy-like) truncation and a light Gaussian blur of
    the likelihood surface before the 50/90 % areas are taken. Removes the 'wave' bands."""
    lat0 = sum(m["lat"] for m in members) / len(members)
    lon0 = sum(m["lon"] for m in members) / len(members)
    kx = 111.320 * max(0.2, math.cos(math.radians(lat0)))
    icaos = {m["icao"] for m in members}

    def xy(p: dict[str, Any]) -> tuple[float, float]:
        return (p["lon"] - lon0) * kx, (p["lat"] - lat0) * KM_LAT

    mx = [xy(m) for m in members]
    span = max(max(abs(x) for x, _ in mx), max(abs(y) for _, y in mx)) + pad_km
    near = lambda p: min(math.hypot(p[0] - a, p[1] - b) for a, b in mx) <= EPS_KM * 1.5  # noqa: E731
    bpts = [b for b in boundary if near(xy(b))]
    jpts = [j for j in jammed if j["icao"] in icaos]
    cpts = [c for c in clean if abs(xy(c)[0]) <= span and abs(xy(c)[1]) <= span]
    bpts, jpts, cpts = _thin(bpts, 150), _thin(jpts, 150), _thin(cpts, 200)
    B = [(*xy(p), horizon_km(p["alt_m"])) for p in bpts]
    J = [(*xy(p), horizon_km(p["alt_m"])) for p in jpts]
    C = [(*xy(p), horizon_km(p["alt_m"])) for p in cpts]
    wsum = len(B) + len(J) + 0.3 * len(C)
    n = max(3, int(2 * span / step_km))
    xs = [-span + step_km * (i + 0.5) for i in range(n)]

    def _rho(e2: float) -> float:
        return e2 if e2 < TRUNC2 else TRUNC2

    def _rho_soft(e2: float) -> float:
        # Soft cap: ~e² near zero, bends smoothly into the same TRUNC2 ceiling as the hard cap
        # (p-norm soft-min, p=4). An unbounded Cauchy/Huber term let far outliers drag the fit.
        if e2 <= 0.0:
            return 0.0
        return (e2 ** -4 + TRUNC2 ** -4) ** -0.25

    def cost_rp(db: list, dj: list, dc: list, rp: float, rho: Any) -> float:
        acc = 0.0
        for d, h in db:
            e = d - (h if h < rp else rp)
            acc += rho(e * e)
        for d, h in dj:
            e = d - (h if h < rp else rp)
            if e > 0:
                acc += rho(e * e)
        for d, h in dc:
            e = (h if h < rp else rp) - d - 20.0
            if e > 0:
                acc += 0.3 * e * e
        return acc

    def cost_smooth(x: float, y: float) -> tuple[float, float]:
        db = [(math.hypot(px - x, py - y), h) for px, py, h in B]
        dj = [(math.hypot(px - x, py - y), h) for px, py, h in J]
        dc = [(math.hypot(px - x, py - y), h) for px, py, h in C]
        vals = [cost_rp(db, dj, dc, rp, _rho_soft) for rp in RP_KM]
        k = min(range(len(RP_KM)), key=lambda i: vals[i])
        lo = math.log(RP_KM[max(0, k - 1)])
        hi = math.log(RP_KM[min(len(RP_KM) - 1, k + 1)])
        g = (math.sqrt(5) - 1) / 2
        a, b = hi - g * (hi - lo), lo + g * (hi - lo)
        fa, fb = cost_rp(db, dj, dc, math.exp(a), _rho_soft), cost_rp(db, dj, dc, math.exp(b), _rho_soft)
        for _ in range(10):
            if fa < fb:
                hi, b, fb = b, a, fa
                a = hi - g * (hi - lo)
                fa = cost_rp(db, dj, dc, math.exp(a), _rho_soft)
            else:
                lo, a, fa = a, b, fb
                b = lo + g * (hi - lo)
                fb = cost_rp(db, dj, dc, math.exp(b), _rho_soft)
        best, brp = (fa, math.exp(a)) if fa < fb else (fb, math.exp(b))
        if vals[k] < best:
            best, brp = vals[k], RP_KM[k]
        return best / max(1.0, wsum), round(brp, 1)

    def cost_at(x: float, y: float) -> tuple[float, float]:
        if smooth:
            return cost_smooth(x, y)
        db = [(math.hypot(px - x, py - y), h) for px, py, h in B]
        dj = [(math.hypot(px - x, py - y), h) for px, py, h in J]
        dc = [(math.hypot(px - x, py - y), h) for px, py, h in C]
        best, brp = math.inf, RP_KM[-1]
        for rp in RP_KM:
            acc = 0.0
            for d, h in db:
                e = d - (h if h < rp else rp)
                e2 = e * e
                acc += e2 if e2 < TRUNC2 else TRUNC2
            for d, h in dj:
                e = d - (h if h < rp else rp)
                if e > 0:
                    e2 = e * e
                    acc += e2 if e2 < TRUNC2 else TRUNC2
            for d, h in dc:
                e = (h if h < rp else rp) - d - 20.0
                if e > 0:
                    acc += 0.3 * e * e
            if acc < best:
                best, brp = acc, rp
        return best / max(1.0, wsum), brp

    surf: list[tuple[float, float, float, float]] = []
    for y in xs:
        for x in xs:
            c, rp = cost_at(x, y)
            surf.append((x, y, c, rp))
    cmin = min(s[2] for s in surf)
    # refine the best cell on a 4 km grid
    bx, by_, _, brp = min(surf, key=lambda s: s[2])
    fine_best = (bx, by_, cmin, brp)
    for i in range(-5, 6):
        for j in range(-5, 6):
            x, y = bx + i * step_km / 5, by_ + j * step_km / 5
            c, rp = cost_at(x, y)
            if c < fine_best[2]:
                fine_best = (x, y, c, rp)
    sigma2 = max(cmin, 20.0 ** 2)
    n_eff = min(max(1.0, len(B) + 0.5 * len(J)), 30.0)
    ll = [-0.5 * n_eff * (s[2] - cmin) / sigma2 for s in surf]
    top = max(ll)
    w = [math.exp(v - top) for v in ll]
    if smooth:  # light Gaussian blur (sigma ≈ 0.6 cell = 12 km, 3×3) of the likelihood before the HPD areas
        kern = ((0.0277, 0.1110, 0.0277), (0.1110, 0.4452, 0.1110), (0.0277, 0.1110, 0.0277))
        bw = [0.0] * len(w)
        for iy in range(n):
            for ix in range(n):
                acc_w = 0.0
                for dy in (-1, 0, 1):
                    yy = iy + dy
                    if 0 <= yy < n:
                        for dx in (-1, 0, 1):
                            xx = ix + dx
                            if 0 <= xx < n:
                                acc_w += kern[dy + 1][dx + 1] * w[yy * n + xx]
                bw[iy * n + ix] = acc_w
        w = bw
    tot = sum(w)
    mass = [v / tot for v in w]
    order = sorted(range(len(mass)), key=lambda i: -mass[i])
    acc, cells, area50, area90 = 0.0, [], None, None
    ca = step_km * step_km
    for k, i in enumerate(order):
        if acc >= 0.99:
            break
        lvl = 50 if acc < 0.5 else 90 if acc < 0.9 else 99
        acc += mass[i]
        x, y = surf[i][0], surf[i][1]
        la, lo = lat0 + y / KM_LAT, lon0 + x / kx
        hl, hw = step_km / 2 / KM_LAT, step_km / 2 / kx
        cells.append({"lat": round(la, 5), "lon": round(lo, 5), "p": round(mass[i], 6), "hpd": lvl,
                      "bbox": [round(lo - hw, 5), round(la - hl, 5), round(lo + hw, 5), round(la + hl, 5)]})
        if area50 is None and acc >= 0.5:
            area50 = (k + 1) * ca
        if area90 is None and acc >= 0.9:
            area90 = (k + 1) * ca
    pmax = cells[0]["p"] if cells else 1.0
    for c in cells:
        c["rel"] = round(c["p"] / pmax, 4)
    fx, fy, fc, frp = fine_best
    return {
        "lat": round(lat0 + fy / KM_LAT, 4), "lon": round(lon0 + fx / kx, 4),
        "r_power_km": frp, "rms_km": round(math.sqrt(max(0.0, fc)), 1),
        "area_50_km2": area50, "area_90_km2": area90, "cells": cells,
        "n_aircraft": len(icaos), "n_boundary": len(B), "n_jammed": len(J), "n_clean": len(C),
        "members_center": {"lat": round(lat0, 4), "lon": round(lon0, 4)},
    }


def estimate(rows: list[dict[str, Any]], *, now: float | None = None, minutes: float = 45.0,
             smooth: bool = False) -> dict[str, Any]:
    """Full pipeline on window rows -> {state, text, estimates[...]} (no DB access)."""
    from storningsverket.localize.ellipse import ellipse_from_cells

    t0 = time.time()
    prep = prepare(rows)
    nj = prep["n_jammed_aircraft"]
    out: dict[str, Any] = {
        "method": "radio_horizon_transitions", "window_min": minutes, "n_aircraft": prep["n_aircraft"],
        "n_jammed_aircraft": nj, "n_boundary": len(prep["boundary"]), "dropped": prep["dropped"], "estimates": [],
    }
    if nj < MIN_AIRCRAFT:
        out.update(state="too_few", text=f"för få störda flygplan (n={nj})")
        return out
    # Candidates: one robust fit per local cluster (wide, chained clusters are bisected first).
    # Then keep the sharpest candidates and drop those whose jammed aircraft are already explained
    # by a kept source (a strong jammer reaches 300-400 km at cruise level, so its far edge forms
    # its own cluster that must not become a "source" of its own).
    cands = []
    for g in split_wide(cluster(prep["jammed"]))[:14]:
        r = fit_cluster(g, prep["boundary"], prep["jammed"], prep["clean"])
        r["_members"] = g
        cands.append(r)
    cands.sort(key=lambda r: -(r["n_boundary"] + 1) / math.sqrt(r["area_50_km2"] or 1e9))
    ests = []
    for r in cands:
        mem = r["_members"]
        if ests:
            expl = 0
            for m in mem:
                # explained = inside the radio horizon of an already kept, well-determined source
                if any(e["quality"] == "god" and _hav_km(m["lat"], m["lon"], e["lat"], e["lon"]) <= horizon_km(m["alt_m"]) + 30.0 for e in ests):
                    expl += 1
            if expl >= 0.7 * len(mem):
                continue
        r["ellipse"] = ellipse_from_cells(r["cells"])
        a90 = r["area_90_km2"] or 0
        if r["n_boundary"] >= 4 and (r["area_50_km2"] or 1e9) <= 20000:
            r["quality"] = "god"
        elif r["n_boundary"] >= 3 and a90 <= 150000:
            r["quality"] = "osäker"
        else:
            r["quality"] = "sökområde"
        r["show_point"] = r["quality"] != "sökområde"
        ests.append(r)
    ests = merge_close(ests)
    # Candidate selection, ranking and quality always come from the v0.5.0 banded fit, so the set of
    # sources is identical in both modes. UTJÄMNAD KARTA then redraws each kept source's surface with
    # the smooth fit; if its peak would move outside the banded 50 % radius (another local optimum),
    # the banded result is kept for that source (smooth_fallback).
    for r in ests:
        mem = r.pop("_members", None)
        if not smooth or mem is None:
            continue
        rs = fit_cluster(mem, prep["boundary"], prep["jammed"], prep["clean"], smooth=True)
        lim = max(25.0, math.sqrt((r.get("area_50_km2") or 0) / math.pi))
        shift = _hav_km(r["lat"], r["lon"], rs["lat"], rs["lon"])
        if shift > lim or not rs["cells"]:
            r["smooth_fallback"] = True
            continue
        for k in ("lat", "lon", "r_power_km", "rms_km", "area_50_km2", "area_90_km2", "cells"):
            r[k] = rs[k]
        r["ellipse"] = ellipse_from_cells(rs["cells"])
        r["smooth_shift_km"] = round(shift, 1)
    for r in cands:
        r.pop("_members", None)
    out["smooth"] = bool(smooth)
    out["estimates"] = ests
    out["state"] = "ok"
    out["text"] = (f"1 störkälla uppskattad" if len(ests) == 1 else f"{len(ests)} störkällor uppskattade") + f" ({nj} störda flygplan, {len(prep['boundary'])} gränspassager, {int(minutes)} min)"
    out["compute_s"] = round(time.time() - t0, 2)
    return out


def track(prev: list[dict[str, Any]], ests: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    """Associate new estimates with recent ones (<= 120 km, <= 30 min) -> track_id, motion."""
    used: set[int] = set()
    next_id = max([p.get("track_id") or 0 for p in prev] + [0]) + 1
    for e in ests:
        best = None
        for p in prev:
            tid = p.get("track_id")
            if tid in used or now - p["t"] > 1800:
                continue
            d = _hav_km(e["lat"], e["lon"], p["lat"], p["lon"])
            if d <= 120 and (best is None or d < best[0]):
                best = (d, tid)
        if best:
            e["track_id"] = best[1]
        else:
            e["track_id"] = next_id
            next_id += 1
        used.add(e["track_id"])
    return ests


def motion(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Steady movement of one track over its last hour -> speed (kn), course, moving flag."""
    h = sorted(history, key=lambda p: p["t"])
    if len(h) < 3:
        return {"moving": False}
    a, b = h[0], h[-1]
    dt_h = (b["t"] - a["t"]) / 3600.0
    if dt_h < 0.25:
        return {"moving": False}
    d = _hav_km(a["lat"], a["lon"], b["lat"], b["lon"])
    kn = d / dt_h / 1.852
    unc = math.sqrt((b.get("area_50_km2") or 1e4) / math.pi)
    # consistency: middle points close to the a->b line
    kx = 111.320 * math.cos(math.radians(a["lat"]))
    vx, vy = (b["lon"] - a["lon"]) * kx, (b["lat"] - a["lat"]) * KM_LAT
    L = math.hypot(vx, vy) or 1.0
    dev = max(abs(((p["lon"] - a["lon"]) * kx) * vy - ((p["lat"] - a["lat"]) * KM_LAT) * vx) / L for p in h)
    course = (math.degrees(math.atan2(vx, vy)) + 360) % 360
    moving = 3.0 <= kn <= 35.0 and d > max(15.0, unc) and dev < max(25.0, d * 0.5)
    return {"moving": moving, "speed_kn": round(kn, 1), "course_deg": round(course), "moved_km": round(d, 1)}
