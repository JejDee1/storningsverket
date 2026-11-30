"""Tile a large monitoring area with point/radius queries to the free ADS-B APIs.

adsb.fi / airplanes.live answer ``/lat/{lat}/lon/{lon}/dist/{nm}`` with at most
250 nm radius. We cover the configured box with circles whose inscribed squares
tile the box (so no gaps), fetch each tile at the source's 1 request/second
spacing, and merge the answers by ICAO hex (the freshest position wins).

With ``max_tiles_per_cycle`` > 0 only that many tiles are fetched per cycle
(round-robin); aircraft from tiles fetched in earlier cycles are carried for
``stale_seconds`` and marked ``_stale`` so the ingest stores them as excluded
(shown on the map, never counted in hexes, alerts or spoofing tracks).
"""

from __future__ import annotations

import math
import time
from typing import Any

import httpx

from storningsverket.adsb.client import SOURCE_SPECS, AdsbFetchError, RateBudget, _payload_ok, rate_budget, source_url
from storningsverket.config import Settings

NM_KM = 1.852
KM_PER_DEG_LAT = 111.2


def plan_tiles(bbox: list[list[float]], radius_nm: float = 250.0) -> list[tuple[float, float]]:
    """Tile centres (lat, lon) whose circles cover ``bbox`` completely."""
    (lat0, lon0), (lat1, lon1) = bbox
    radius_km = min(float(radius_nm), 250.0) * NM_KM
    side_km = radius_km * math.sqrt(2.0)  # inscribed square of each circle
    n_rows = max(1, math.ceil((lat1 - lat0) * KM_PER_DEG_LAT / side_km))
    row_h = (lat1 - lat0) / n_rows
    tiles: list[tuple[float, float]] = []
    for r in range(n_rows):
        south, north = lat0 + r * row_h, lat0 + (r + 1) * row_h
        lat_c = (south + north) / 2.0
        # Width of the row at its widest edge (the one nearest the equator).
        widest = min(abs(south), abs(north)) if south * north > 0 else 0.0
        km_per_deg_lon = KM_PER_DEG_LAT * max(0.05, math.cos(math.radians(widest)))
        n_cols = max(1, math.ceil((lon1 - lon0) * km_per_deg_lon / side_km))
        col_w = (lon1 - lon0) / n_cols
        for c in range(n_cols):
            tiles.append((round(lat_c, 3), round(lon0 + (c + 0.5) * col_w, 3)))
    return tiles


def tile_covers(tile: tuple[float, float], lat: float, lon: float, radius_nm: float) -> bool:
    from storningsverket.geo import haversine_m

    return haversine_m(tile[0], tile[1], lat, lon) <= min(radius_nm, 250.0) * 1852.0


class TileCache:
    """Round-robin cursor and per-tile cache of the last answer (in-process)."""

    def __init__(self) -> None:
        self.cursor = 0
        self.by_tile: dict[int, tuple[float, list[dict[str, Any]]]] = {}

    def pick(self, n_tiles: int, per_cycle: int) -> list[int]:
        if per_cycle <= 0 or per_cycle >= n_tiles:
            return list(range(n_tiles))
        out = [(self.cursor + i) % n_tiles for i in range(per_cycle)]
        self.cursor = (self.cursor + per_cycle) % n_tiles
        return out


_CACHE = TileCache()


def merge_by_hex(chunks: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Dedupe aircraft seen by several overlapping tiles; newest position wins."""
    best: dict[str, dict[str, Any]] = {}
    for chunk in chunks:
        for ac in chunk:
            hex_id = str(ac.get("hex") or "").lower()
            if not hex_id:
                continue
            old = best.get(hex_id)
            if old is None:
                best[hex_id] = ac
                continue
            age_new = ac.get("seen_pos") if ac.get("seen_pos") is not None else 1e9
            age_old = old.get("seen_pos") if old.get("seen_pos") is not None else 1e9
            stale_new, stale_old = bool(ac.get("_stale")), bool(old.get("_stale"))
            if (stale_old and not stale_new) or (stale_old == stale_new and age_new < age_old):
                best[hex_id] = ac
    return list(best.values())


def fetch_region(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
    budget: RateBudget | None = None,
    cache: TileCache | None = None,
) -> dict[str, Any]:
    """Fetch every (or the next batch of) tile(s) and return one merged v2-style payload."""
    cov = settings.coverage
    tiles = plan_tiles(cov.bbox, cov.tile_radius_nm)
    cache = cache or _CACHE
    budget = budget or rate_budget()
    headers = {"User-Agent": settings.adsb.user_agent, "Accept": "application/json"}
    own = client is None
    http = client or httpx.Client(timeout=20.0, headers=headers, follow_redirects=True)
    chunks: list[list[dict[str, Any]]] = []
    report: list[dict[str, Any]] = []
    newest = 0.0
    try:
        for idx in cache.pick(len(tiles), int(cov.max_tiles_per_cycle)):
            lat, lon = tiles[idx]
            got = None
            for name in cov.sources:
                spec = SOURCE_SPECS.get(name)
                if not spec:
                    continue
                blocked = budget.blocked(name, spec)
                if blocked and "daily limit" in blocked:
                    continue
                url = source_url(name, lat, lon, cov.tile_radius_nm)
                try:
                    budget.wait_if_needed(name, spec)
                    resp = http.get(url, headers=headers)
                    budget.record(name)
                    try:
                        body = resp.json()
                    except ValueError:
                        body = {}
                except httpx.HTTPError as exc:
                    budget.record(name)
                    report.append({"tile": idx, "source": name, "error": str(exc)[:120]})
                    continue
                if not isinstance(body, dict) or not _payload_ok(resp.status_code, body):
                    report.append({"tile": idx, "source": name, "error": f"HTTP {resp.status_code}"})
                    continue
                got = (name, body)
                break
            if got is None:
                continue
            name, body = got
            ac = list(body.get("ac") or body.get("aircraft") or [])
            now = body.get("now") or body.get("ctime")
            if now:
                newest = max(newest, float(now) / (1000.0 if float(now) > 1e11 else 1.0))
            cache.by_tile[idx] = (time.monotonic(), ac)
            chunks.append(ac)
            report.append({"tile": idx, "source": name, "n": len(ac)})
        fetched = {r["tile"] for r in report if "n" in r}
        if not fetched:
            raise AdsbFetchError(
                "All coverage tiles failed: " + "; ".join(f"{r['tile']}/{r['source']}: {r.get('error')}" for r in report[:6]),
                tried=report,
            )
        # Carry recent aircraft from tiles not fetched this cycle (rotation only).
        horizon = time.monotonic() - float(cov.stale_seconds)
        n_carried = 0
        for idx, (seen, ac) in list(cache.by_tile.items()):
            if idx in fetched or idx >= len(tiles):
                continue
            if seen < horizon:
                cache.by_tile.pop(idx, None)
                continue
            carried = [dict(a, _stale=True) for a in ac]
            n_carried += len(carried)
            chunks.append(carried)
        merged = merge_by_hex(chunks)
        return {
            "ac": merged,
            "now": int((newest or time.time()) * 1000),
            "total": len(merged),
            "_meta": {
                "source": "+".join(sorted({r["source"] for r in report if "n" in r})),
                "coverage": True,
                "tiles_total": len(tiles),
                "tiles_fetched": len(fetched),
                "carried": n_carried,
                "tiles": report,
            },
        }
    finally:
        if own:
            http.close()
