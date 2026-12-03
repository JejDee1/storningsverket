"""15-minute mean SNR, LOESS trend and Z-score anomalies (X4)."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

WINDOW_SEC = 15 * 60
Z_THRESH = 2.5


def _epoch(ts: str) -> float:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window_means(samples: list[dict[str, Any]], *, window_sec: int = WINDOW_SEC) -> list[dict[str, Any]]:
    """15-min mean SNR per station / constellation / band."""
    buckets: dict[tuple[str, str, str, int], list[float]] = defaultdict(list)
    for s in samples:
        ts = s.get("ts")
        if ts is None or s.get("snr") is None:
            continue
        slot = int(_epoch(ts) // window_sec * window_sec)
        key = (str(s.get("station") or ""), str(s.get("constellation") or s.get("sys") or ""), str(s.get("band") or ""), slot)
        buckets[key].append(float(s["snr"]))
    out = []
    for (station, constel, band, slot), vals in sorted(buckets.items(), key=lambda kv: kv[0][3]):
        out.append({
            "ts": _iso(slot),
            "station": station,
            "constellation": constel,
            "band": band,
            "n": len(vals),
            "snr_mean": round(sum(vals) / len(vals), 2),
        })
    return out


def loess(xs: list[float], ys: list[float], *, frac: float = 0.4, degree: int = 1) -> list[float]:
    """Simple LOESS (locally weighted linear regression). ``frac`` is the neighbourhood fraction."""
    n = len(xs)
    if n == 0:
        return []
    if n == 1:
        return [ys[0]]
    k = max(2, int(math.ceil(frac * n)))
    fit: list[float] = []
    for i, x0 in enumerate(xs):
        dist = [abs(x - x0) for x in xs]
        order = sorted(range(n), key=lambda j: dist[j])[:k]
        dmax = dist[order[-1]] or 1.0
        w = []
        for j in order:
            u = dist[j] / dmax
            w.append((1.0 - u ** 3) ** 3 if u < 1 else 0.0)
        # weighted linear regression y = a + b x
        sw = sum(w)
        if sw <= 0:
            fit.append(ys[i])
            continue
        sx = sum(w[t] * xs[order[t]] for t in range(k))
        sy = sum(w[t] * ys[order[t]] for t in range(k))
        sxx = sum(w[t] * xs[order[t]] ** 2 for t in range(k))
        sxy = sum(w[t] * xs[order[t]] * ys[order[t]] for t in range(k))
        denom = sw * sxx - sx * sx
        if abs(denom) < 1e-12 or degree < 1:
            fit.append(sy / sw)
            continue
        b = (sw * sxy - sx * sy) / denom
        a = (sy - b * sx) / sw
        fit.append(a + b * x0)
    return fit


def zscore_anomalies(
    series: list[dict[str, Any]],
    *,
    z_thresh: float = Z_THRESH,
) -> list[dict[str, Any]]:
    """LOESS residual Z-score per station/constellation/band. Negative z = SNR drop."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in series:
        groups[(row.get("station") or "", row.get("constellation") or "", row.get("band") or "")].append(row)
    out: list[dict[str, Any]] = []
    for key, rows in groups.items():
        rows = sorted(rows, key=lambda r: r["ts"])
        xs = [_epoch(r["ts"]) for r in rows]
        ys = [float(r["snr_mean"]) for r in rows]
        # Centre x for numerical stability
        x0 = xs[0]
        xn = [(x - x0) / 900.0 for x in xs]  # units of 15 min
        trend = loess(xn, ys)
        resid = [ys[i] - trend[i] for i in range(len(ys))]
        if len(resid) >= 3:
            mean_r = sum(resid) / len(resid)
            var = sum((v - mean_r) ** 2 for v in resid) / max(1, len(resid) - 1)
            std = math.sqrt(var) if var > 1e-9 else 1.0
        else:
            std = 1.0
        for i, r in enumerate(rows):
            z = resid[i] / std if std else 0.0
            item = dict(r)
            item["snr_trend"] = round(trend[i], 2)
            item["residual"] = round(resid[i], 2)
            item["z"] = round(z, 2)
            item["anomaly"] = bool(z <= -abs(z_thresh))
            out.append(item)
    return out


def assess_station(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Latest anomaly flag per station for the map / jamming assessment."""
    latest: dict[str, dict[str, Any]] = {}
    for r in sorted(rows, key=lambda x: x.get("ts") or ""):
        sid = r.get("station") or ""
        prev = latest.get(sid)
        if not prev or r["ts"] >= prev["ts"]:
            # keep a combined flag if any band/constellation is anomalous at this ts
            if prev and prev["ts"] == r["ts"]:
                prev["anomaly"] = prev.get("anomaly") or r.get("anomaly")
                prev["z"] = min(prev.get("z") or 0, r.get("z") or 0)
                prev["bands"] = list({*prev.get("bands", []), r.get("band")})
            else:
                latest[sid] = {
                    "station": sid,
                    "ts": r["ts"],
                    "anomaly": bool(r.get("anomaly")),
                    "z": r.get("z"),
                    "snr_mean": r.get("snr_mean"),
                    "constellation": r.get("constellation"),
                    "band": r.get("band"),
                    "bands": [r.get("band")] if r.get("band") else [],
                }
    return {"stations": list(latest.values()), "n_anomaly": sum(1 for v in latest.values() if v.get("anomaly"))}
