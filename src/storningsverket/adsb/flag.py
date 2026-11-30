"""Flag GNSS degradation from NIC/NACp and drop MLAT/TIS-B positions."""

from __future__ import annotations

from typing import Any

from storningsverket.config import FlaggingConfig


MLAT_TYPES = {"mlat"}
TISB_PREFIXES = ("tisb",)


def is_mlat(obs: dict[str, Any]) -> bool:
    msg_type = (obs.get("msg_type") or "").lower()
    if msg_type in MLAT_TYPES:
        return True
    mlat = obs.get("mlat") or []
    return bool(mlat) and any(field in ("lat", "lon") for field in mlat)


def is_tisb(obs: dict[str, Any]) -> bool:
    msg_type = (obs.get("msg_type") or "").lower()
    if any(msg_type.startswith(prefix) for prefix in TISB_PREFIXES):
        return True
    icao = obs.get("icao") or obs.get("hex_raw") or ""
    if str(icao).startswith("~"):
        return True
    tisb = obs.get("tisb") or []
    return bool(tisb) and any(field in ("lat", "lon") for field in tisb)


def flag_observation(
    obs: dict[str, Any],
    cfg: FlaggingConfig,
    baseline: tuple[str, int] | None = None,
) -> dict[str, Any]:
    """Flag NIC/NACp degradation.

    ``baseline`` is an optional learned ``(basis, floor)`` for this airframe
    (see adsb/baseline.py). With a mature baseline the NIC limit becomes
    ``min(cfg.nic_threshold, floor)``; without one the fixed threshold is used.
    """
    out = dict(obs)
    reason = None
    if cfg.exclude_mlat and is_mlat(obs):
        reason = "mlat"
    elif cfg.exclude_tisb and is_tisb(obs):
        reason = "tisb"
    elif out.get("lat") is None or out.get("lon") is None:
        reason = "no_pos"
    elif not out.get("icao"):
        reason = "no_icao"

    out["excluded_reason"] = reason
    nic = out.get("nic")
    nacp = out.get("nac_p")
    integrity_unknown = reason is None and nic is None
    nic_limit = cfg.nic_threshold
    basis = "fixed"
    if baseline is not None and getattr(cfg, "baseline", True):
        basis, floor = baseline
        nic_limit = min(cfg.nic_threshold, int(floor))
        out["nic_floor"] = int(floor)
    else:
        out["nic_floor"] = None
    out["nic_basis"] = basis
    low_nic = reason is None and nic is not None and nic < nic_limit
    low_nacp = reason is None and nacp is not None and nacp < cfg.nacp_threshold
    # gpsOkBefore is an extra degradation hint from readsb, never enough on its own
    # to count as "bad" when NIC is healthy, but it flags when NIC is missing.
    gps_lost = reason is None and out.get("gps_ok_before") is not None
    if integrity_unknown and gps_lost:
        low_nic = True
        integrity_unknown = False
    out["integrity_unknown"] = bool(integrity_unknown)
    out["low_nic"] = bool(low_nic)
    out["low_nacp"] = bool(low_nacp)
    out["degraded"] = bool(reason is None and not integrity_unknown and (low_nic or low_nacp))
    return out
