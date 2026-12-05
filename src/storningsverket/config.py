"""Load YAML configuration with safe defaults. Paths use pathlib only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_HOME_LAT = 57.70
DEFAULT_HOME_LON = 12.40
ZOOM_PRESETS_KM = (5, 20, 50, 100, 200, 500)
# Whole Baltic Sea region incl. Norway, Finland, Sweden, Denmark, the Baltic states,
# the Gulf of Finland and the Kaliningrad area: [[south, west], [north, east]].
BALTIC_BBOX = [[53.0, 4.0], [71.5, 32.0]]


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class Region:
    lat: float = DEFAULT_HOME_LAT
    lon: float = DEFAULT_HOME_LON
    radius_nm: float = 250.0


@dataclass
class Home:
    name: str = "Fotskal"
    lat: float = DEFAULT_HOME_LAT
    lon: float = DEFAULT_HOME_LON


@dataclass
class AdsbConfig:
    sources: list[str] = field(default_factory=lambda: ["adsb.fi", "adsb.lol", "airplanes.live"])
    poll_seconds: int = 60
    readsb_url: str = ""
    opensky: bool = False
    user_agent: str = "storningsverket/0.1 (+https://github.com/JejDee1/storningsverket)"


@dataclass
class AisConfig:
    enabled: bool = True
    digitraffic: bool = True
    kystverket: bool = True
    aisstream_key: str = ""
    aisstream_bbox: list[list[float]] = field(default_factory=lambda: [[55.3, 9.6], [59.7, 13.2]])
    aisstream_seconds: float = 20.0
    poll_seconds: int = 60
    kystverket_seconds: float = 8.0
    radius_nm: float = 400.0
    # Key-based sources (free registration). Keys are best entered in the app
    # (INSTÄLLNINGAR) - they are then kept in keys.json, not in this file.
    barentswatch: bool = True  # used only when a client id + secret exist
    barentswatch_client_id: str = ""
    barentswatch_client_secret: str = ""
    aishub: bool = True  # used only when a username exists
    aishub_username: str = ""


@dataclass
class ReceiverInput:
    """One optional own receiver. kind 'av' = off."""

    kind: str = "av"
    host: str = "127.0.0.1"
    port: int = 0
    url: str = ""
    # Antenna position: "hem" = same as home (follows home when it changes), "egen" = below
    position: str = "hem"
    name: str = ""
    lat: float | None = None
    lon: float | None = None
    alt_m: float | None = None


# Sensor types in the list form (v0.3.3). ADS-B: beast/sbs/json; AIS: nmea-tcp/nmea-udp; av = off.
SENSOR_KINDS = ("av", "beast", "sbs", "json", "nmea-tcp", "nmea-udp", "ais-http", "ais-ws", "gnss")
SENSOR_KIND_ALIAS = {"tcp": "nmea-tcp", "udp": "nmea-udp", "ais-tcp": "nmea-tcp", "ais-udp": "nmea-udp", "ais-json": "ais-http", "http": "ais-http", "ws": "ais-ws", "websocket": "ais-ws", "ubx": "gnss", "nmea": "gnss", "gps": "gnss", "off": "av", "": "av"}


def sensor_family(kind: str) -> str:
    return "adsb" if kind in ("beast", "sbs", "json") else "ais" if kind in ("nmea-tcp", "nmea-udp", "ais-http", "ais-ws") else "gnss" if kind == "gnss" else ""


@dataclass
class SensorConfig:
    """One own sensor (receiver) in the ``sensors:`` list. Any number of them may run at once."""

    id: str = ""
    name: str = ""
    kind: str = "av"
    host: str = "127.0.0.1"
    port: int = 0
    url: str = ""
    # Sensorplats: "hem" = same as the pejlplats (follows it), "egen" = place_name/lat/lon below
    position: str = "hem"
    place_name: str = ""
    lat: float | None = None
    lon: float | None = None
    alt_m: float | None = None
    # GNSS (F6): serial/USB device (COM3, /dev/ttyACM0) and baud; empty device = TCP host:port
    device: str = ""
    baud: int = 115200

    @property
    def family(self) -> str:
        return sensor_family(self.kind)


@dataclass
class ReceiversConfig:
    adsb: ReceiverInput = field(default_factory=ReceiverInput)  # av | beast | sbs | json
    ais: ReceiverInput = field(default_factory=ReceiverInput)  # av | tcp | udp


@dataclass
class FlaggingConfig:
    nic_threshold: int = 7
    nacp_threshold: int = 8
    exclude_mlat: bool = True
    exclude_tisb: bool = True
    baseline: bool = True
    baseline_min_icao: int = 20
    baseline_min_type: int = 50


@dataclass
class CrosscheckConfig:
    """Compare the primary ADS-B snapshot with a second free source (sampled)."""

    enabled: bool = True
    secondary: str = "auto"
    max_per_day: int = 300
    position_tolerance_km: float = 5.0


@dataclass
class NotifyConfig:
    """Windows desktop notifications (no-op elsewhere)."""

    enabled: bool = True
    radius_km: float = 100.0
    min_priority: str = "P1"
    include_spoofing: bool = True
    cooldown_minutes: float = 30.0
    max_per_run: int = 3
    backend: str = "auto"  # auto (PowerShell toast) | plyer | none


@dataclass
class ReportConfig:
    """Open daily report under <data_dir>/reports/<day>/ (never posted)."""

    enabled: bool = True
    auto: bool = True


@dataclass
class SpoofConfig:
    """Thresholds for spoofing detection (separate from jamming/NIC flagging)."""

    enabled: bool = True
    window_minutes: float = 30.0
    max_speed_kt: float = 900.0
    jump_km: float = 30.0
    jump_max_dt_s: float = 300.0
    min_dt_s: float = 10.0
    gs_mismatch_kt: float = 250.0
    loop_turn_deg: float = 720.0
    loop_radius_km: float = 8.0
    loop_min_points: int = 6
    cluster_km: float = 1.0
    cluster_min: int = 4
    cluster_alt_spread_ft: float = 8000.0
    cluster_min_alt_ft: float = 1500.0


@dataclass
class VesselSpoofConfig:
    """AIS vessel spoofing (F1): jumps, on-land positions, loops, clusters."""

    enabled: bool = True
    window_minutes: float = 60.0
    max_speed_kt: float = 70.0
    jump_km: float = 8.0
    jump_max_dt_s: float = 300.0
    min_dt_s: float = 5.0
    sog_mismatch_kt: float = 40.0
    loop_turn_deg: float = 720.0
    loop_radius_km: float = 3.0
    loop_min_points: int = 8
    cluster_km: float = 0.05
    cluster_min: int = 3
    cluster_min_sog_kt: float = 3.0
    cluster_window_s: float = 180.0
    cluster_priority: str = "P2"
    land_fringe_km: float = 8.0
    land_min_reports: int = 2
    ignore_ports: bool = True


@dataclass
class OsintConfig:
    """OSINT panel (O1–O5). Tips with source links, never treated as fact."""

    enabled: bool = True
    x_enabled: bool = False  # stays off until the user opts in + stores a bearer
    kp_threshold: float = 5.0
    rss_feeds: list | None = None


@dataclass
class CoverageConfig:
    """Monitoring area. Fotskäl stays home; this only widens what is fetched."""

    enabled: bool = True
    bbox: list[list[float]] = field(default_factory=lambda: [list(p) for p in BALTIC_BBOX])
    tile_radius_nm: float = 250.0
    max_tiles_per_cycle: int = 0  # 0 = every tile each cycle; >0 rotates tiles over cycles
    stale_seconds: int = 300  # rotated tiles: how long cached aircraft stay on the map
    sources: list[str] = field(default_factory=lambda: ["adsb.fi", "airplanes.live"])
    ais_follow: bool = True  # AIS filter and aisstream box follow the coverage box
    p3_radius_km: float = 400.0  # single-aircraft P3 alerts only this close to home
    max_alerts: int = 400
    retention_hours: float = 24.0  # raw observations / AIS rows kept in SQLite
    hex_retention_days: float = 30.0


@dataclass
class AggregationConfig:
    h3_resolution: int = 5
    bucket_seconds: int = 900
    min_sample_count: int = 5
    yellow_pct: float = 2.0
    red_pct: float = 10.0
    # v0.5.0 live map layer (rolling window, coarser cells, lower floor)
    live_window_minutes: int = 60
    live_resolution: int = 4
    live_min_sample: int = 3


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path("data"))
    database: Path = field(default_factory=lambda: Path("data") / "stv.sqlite")
    host: str = "127.0.0.1"
    port: int = 8000
    region: Region = field(default_factory=Region)
    home: Home = field(default_factory=Home)
    zoom_presets_km: tuple[int, ...] = ZOOM_PRESETS_KM
    adsb: AdsbConfig = field(default_factory=AdsbConfig)
    ais: AisConfig = field(default_factory=AisConfig)
    flagging: FlaggingConfig = field(default_factory=FlaggingConfig)
    aggregation: AggregationConfig = field(default_factory=AggregationConfig)
    spoofing: SpoofConfig = field(default_factory=SpoofConfig)
    vessel_spoofing: VesselSpoofConfig = field(default_factory=VesselSpoofConfig)
    crosscheck: CrosscheckConfig = field(default_factory=CrosscheckConfig)
    notifications: NotifyConfig = field(default_factory=NotifyConfig)
    reports: ReportConfig = field(default_factory=ReportConfig)
    coverage: CoverageConfig = field(default_factory=CoverageConfig)
    osint: OsintConfig = field(default_factory=OsintConfig)
    receivers: ReceiversConfig = field(default_factory=ReceiversConfig)  # v0.3.1/0.3.2 form, read for migration only
    sensors: list[SensorConfig] = field(default_factory=list)
    # True when ``sensors`` was built from an old ``receivers:`` block (written back as ``sensors:`` at start)
    sensors_migrated: bool = False
    config_path: Path | None = None

    @property
    def db_path(self) -> Path:
        return self.database if self.database.is_absolute() else Path.cwd() / self.database

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir if self.data_dir.is_absolute() else Path.cwd() / self.data_dir

    def pid_path(self) -> Path:
        return self.resolved_data_dir / "stv.pid"

    def public_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "home": {"name": self.home.name, "lat": self.home.lat, "lon": self.home.lon},
            "region": {
                "lat": self.region.lat,
                "lon": self.region.lon,
                "radius_nm": self.region.radius_nm,
            },
            "zoom_presets_km": list(self.zoom_presets_km),
            "coverage": {
                "enabled": self.coverage.enabled,
                "bbox": self.coverage.bbox if self.coverage.enabled else None,
                "tile_radius_nm": self.coverage.tile_radius_nm,
                "retention_hours": self.coverage.retention_hours,
            },
            "aggregation": {
                "h3_resolution": self.aggregation.h3_resolution,
                "bucket_seconds": self.aggregation.bucket_seconds,
                "min_sample_count": self.aggregation.min_sample_count,
                "yellow_pct": self.aggregation.yellow_pct,
                "red_pct": self.aggregation.red_pct,
            },
            "flagging": {
                "nic_threshold": self.flagging.nic_threshold,
                "nacp_threshold": self.flagging.nacp_threshold,
                "baseline": bool(self.flagging.baseline),
                "baseline_min_icao": self.flagging.baseline_min_icao,
                "baseline_min_type": self.flagging.baseline_min_type,
            },
            "adsb": {
                "sources": list(self.adsb.sources),
                "poll_seconds": self.adsb.poll_seconds,
                "has_readsb": bool(self.adsb.readsb_url),
                "opensky": bool(self.adsb.opensky),
            },
            "notifications": {
                "enabled": bool(self.notifications.enabled),
                "radius_km": self.notifications.radius_km,
                "min_priority": self.notifications.min_priority,
                "include_spoofing": bool(self.notifications.include_spoofing),
            },
            "crosscheck": {
                "enabled": bool(self.crosscheck.enabled),
                "secondary": self.crosscheck.secondary,
                "max_per_day": self.crosscheck.max_per_day,
            },
            "spoofing": {
                "enabled": bool(self.spoofing.enabled),
                "window_minutes": self.spoofing.window_minutes,
                "max_speed_kt": self.spoofing.max_speed_kt,
            },
            "ais": {
                "enabled": bool(self.ais.enabled),
                "digitraffic": bool(self.ais.digitraffic),
                "kystverket": bool(self.ais.kystverket),
                "has_aisstream_key": bool(self.ais.aisstream_key),
                "aisstream_bbox": self.ais.aisstream_bbox,
                "poll_seconds": self.ais.poll_seconds,
                "radius_nm": self.ais.radius_nm,
            },
        }


def _num(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _sensor_config(raw: Any, index: int = 0) -> SensorConfig | None:
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "av").strip().lower()
    kind = SENSOR_KIND_ALIAS.get(kind, kind)
    if kind not in SENSOR_KINDS:
        kind = "av"
    try:
        port = int(raw.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    pos = str(raw.get("position") or "hem").strip().lower()
    pos = {"pejlplats": "hem", "sensorplats": "egen"}.get(pos, pos)
    lat, lon = _num(raw.get("lat")), _num(raw.get("lon"))
    if pos != "egen" or lat is None or lon is None:
        pos = "hem"
    sid = "".join(c for c in str(raw.get("id") or "") if c.isalnum() or c in "-_")[:24] or f"s{index + 1}"
    return SensorConfig(
        id=sid,
        name=str(raw.get("name") or "").strip()[:40],
        kind=kind,
        host=str(raw.get("host") or "127.0.0.1").strip(),
        port=port,
        url=str(raw.get("url") or "").strip(),
        position=pos,
        place_name=str(raw.get("place_name") or "").strip()[:40] if pos == "egen" else "",
        lat=lat if pos == "egen" else None,
        lon=lon if pos == "egen" else None,
        alt_m=_num(raw.get("alt_m")),
        device=str(raw.get("device") or "").strip()[:80] if kind == "gnss" else "",
        baud=_int_or(raw.get("baud"), 115200) if kind == "gnss" else 115200,
    )


def _int_or(v: Any, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _dedupe_ids(items: list[SensorConfig]) -> None:
    seen: set[str] = set()
    for i, sc in enumerate(items):
        base, n = sc.id, 2
        while sc.id in seen:
            sc.id = f"{base}-{n}"
            n += 1
        seen.add(sc.id)


def migrate_receivers(rc: ReceiversConfig) -> list[SensorConfig]:
    """v0.3.1/0.3.2 had one fixed ADS-B and one fixed AIS receiver. Each one that was set (or had a
    sensorplats) becomes a list entry with id 'adsb' / 'ais'; nothing is dropped."""
    out: list[SensorConfig] = []
    for fam, ri, label in (("adsb", rc.adsb, "ADS-B-sensor"), ("ais", rc.ais, "AIS-sensor")):
        if ri.kind in ("", "av") and ri.position != "egen":
            continue
        kind = SENSOR_KIND_ALIAS.get(ri.kind, ri.kind)
        if kind not in SENSOR_KINDS or (kind != "av" and sensor_family(kind) != fam):
            kind = "av"
        out.append(SensorConfig(
            id=fam, name=label, kind=kind, host=ri.host, port=ri.port, url=ri.url,
            position=ri.position, place_name=ri.name if ri.position == "egen" else "",
            lat=ri.lat, lon=ri.lon, alt_m=ri.alt_m,
        ))
    return out


def _receiver_input(raw: Any) -> ReceiverInput:
    raw = raw if isinstance(raw, dict) else {}
    try:
        port = int(raw.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    def num(v: Any) -> float | None:
        try:
            return None if v is None or v == "" else float(v)
        except (TypeError, ValueError):
            return None

    pos = str(raw.get("position") or "hem").strip().lower()
    pos = {"pejlplats": "hem", "sensorplats": "egen"}.get(pos, pos)
    lat, lon = num(raw.get("lat")), num(raw.get("lon"))
    if pos != "egen" or lat is None or lon is None:
        pos = "hem"
    return ReceiverInput(
        kind=str(raw.get("kind") or "av").strip().lower(),
        host=str(raw.get("host") or "127.0.0.1").strip(),
        port=port,
        url=str(raw.get("url") or "").strip(),
        position=pos,
        name=str(raw.get("name") or "").strip(),
        lat=lat,
        lon=lon,
        alt_m=num(raw.get("alt_m")),
    )


def _dataclass_from(cls: Any, raw: dict[str, Any]) -> Any:
    """Build a flat dataclass from a YAML block, casting to each default's type."""
    obj = cls()
    for name, default in vars(obj).items():
        if name not in raw or raw[name] is None:
            continue
        value = raw[name]
        if isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, int):
            value = int(value)
        elif isinstance(default, float):
            value = float(value)
        elif isinstance(default, str):
            value = str(value)
        setattr(obj, name, value)
    return obj


def _as_path(value: Any, default: Path) -> Path:
    if value is None or value == "":
        return default
    return Path(str(value))


def find_config_path(explicit: str | Path | None = None) -> Path | None:
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    env = os.environ.get("STV_CONFIG")
    if env:
        path = Path(env)
        return path if path.is_file() else None
    cwd = Path.cwd() / "config.yaml"
    if cwd.is_file():
        return cwd
    # Only use a config.yaml sitting next to the package when we are actually
    # running from the project root, so tests in a temp dir get the defaults.
    if Path.cwd().resolve() == _project_root():
        bundled = _project_root() / "config.yaml"
        if bundled.is_file():
            return bundled
    example = Path.cwd() / "config.example.yaml"
    if example.is_file():
        return example
    bundled_example = _project_root() / "config.example.yaml"
    return bundled_example if bundled_example.is_file() else None


def load_settings(explicit: str | Path | None = None) -> Settings:
    path = find_config_path(explicit)
    raw: dict[str, Any] = {}
    if path is not None:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    settings = Settings()
    settings.config_path = path
    if "data_dir" in raw:
        settings.data_dir = _as_path(raw["data_dir"], settings.data_dir)
    if "database" in raw:
        settings.database = _as_path(raw["database"], settings.database)
    settings.host = str(raw.get("host", settings.host))
    settings.port = int(raw.get("port", settings.port))
    region = raw.get("region") or {}
    settings.region = Region(
        lat=float(region.get("lat", DEFAULT_HOME_LAT)),
        lon=float(region.get("lon", DEFAULT_HOME_LON)),
        radius_nm=float(region.get("radius_nm", 250.0)),
    )
    home = raw.get("home") or {}
    settings.home = Home(
        name=str(home.get("name", "Fotskal")),
        lat=float(home.get("lat", settings.region.lat)),
        lon=float(home.get("lon", settings.region.lon)),
    )
    if raw.get("zoom_presets_km"):
        settings.zoom_presets_km = tuple(int(x) for x in raw["zoom_presets_km"])
    adsb = raw.get("adsb") or {}
    settings.adsb = AdsbConfig(
        sources=list(adsb.get("sources") or ["adsb.fi", "adsb.lol", "airplanes.live"]),
        poll_seconds=int(adsb.get("poll_seconds", 60)),
        readsb_url=str(adsb.get("readsb_url") or ""),
        opensky=bool(adsb.get("opensky", False)),
        user_agent=str(adsb.get("user_agent") or AdsbConfig.user_agent),
    )
    flag = raw.get("flagging") or {}
    settings.flagging = FlaggingConfig(
        nic_threshold=int(flag.get("nic_threshold", 7)),
        nacp_threshold=int(flag.get("nacp_threshold", 8)),
        exclude_mlat=bool(flag.get("exclude_mlat", True)),
        exclude_tisb=bool(flag.get("exclude_tisb", True)),
        baseline=bool(flag.get("baseline", True)),
        baseline_min_icao=int(flag.get("baseline_min_icao", 20)),
        baseline_min_type=int(flag.get("baseline_min_type", 50)),
    )
    agg = raw.get("aggregation") or {}
    settings.aggregation = AggregationConfig(
        h3_resolution=int(agg.get("h3_resolution", 5)),
        bucket_seconds=int(agg.get("bucket_seconds", 900)),
        min_sample_count=int(agg.get("min_sample_count", 5)),
        live_window_minutes=int(agg.get("live_window_minutes", 60)),
        live_resolution=int(agg.get("live_resolution", 4)),
        live_min_sample=int(agg.get("live_min_sample", 3)),
        yellow_pct=float(agg.get("yellow_pct", 2.0)),
        red_pct=float(agg.get("red_pct", 10.0)),
    )
    spoof = raw.get("spoofing") or {}
    settings.spoofing = _dataclass_from(SpoofConfig, spoof)
    settings.vessel_spoofing = _dataclass_from(VesselSpoofConfig, raw.get("vessel_spoofing") or {})
    settings.crosscheck = _dataclass_from(CrosscheckConfig, raw.get("crosscheck") or {})
    settings.notifications = _dataclass_from(NotifyConfig, raw.get("notifications") or {})
    settings.reports = _dataclass_from(ReportConfig, raw.get("reports") or {})
    cov = raw.get("coverage") or {}
    settings.coverage = _dataclass_from(CoverageConfig, cov)
    settings.osint = _dataclass_from(OsintConfig, raw.get("osint") or {})
    if cov.get("bbox"):
        (a, b), (c, d) = cov["bbox"]
        settings.coverage.bbox = [[min(float(a), float(c)), min(float(b), float(d))], [max(float(a), float(c)), max(float(b), float(d))]]
    if cov.get("sources"):
        settings.coverage.sources = [str(x) for x in cov["sources"]]
    ais = raw.get("ais") or {}
    settings.ais = AisConfig(
        enabled=bool(ais.get("enabled", True)),
        digitraffic=bool(ais.get("digitraffic", True)),
        kystverket=bool(ais.get("kystverket", True)),
        aisstream_key=str(
            ais.get("aisstream_key") or os.environ.get("AISSTREAM_API_KEY") or os.environ.get("STV_AISSTREAM_KEY") or ""
        ).strip(),
        aisstream_bbox=[[float(v) for v in pt] for pt in (ais.get("aisstream_bbox") or [[55.3, 9.6], [59.7, 13.2]])],
        aisstream_seconds=float(ais.get("aisstream_seconds", 20.0)),
        poll_seconds=int(ais.get("poll_seconds", 60)),
        kystverket_seconds=float(ais.get("kystverket_seconds", 8.0)),
        radius_nm=float(ais.get("radius_nm", 400.0)),
        barentswatch=bool(ais.get("barentswatch", True)),
        barentswatch_client_id=str(ais.get("barentswatch_client_id") or "").strip(),
        barentswatch_client_secret=str(ais.get("barentswatch_client_secret") or "").strip(),
        aishub=bool(ais.get("aishub", True)),
        aishub_username=str(ais.get("aishub_username") or "").strip(),
    )
    rc = raw.get("receivers") or {}
    settings.receivers = ReceiversConfig(
        adsb=_receiver_input(rc.get("adsb")),
        ais=_receiver_input(rc.get("ais")),
    )
    if isinstance(raw.get("sensors"), list):
        settings.sensors = [sc for i, item in enumerate(raw["sensors"]) if (sc := _sensor_config(item, i)) is not None]
        _dedupe_ids(settings.sensors)
    elif rc:
        settings.sensors = migrate_receivers(settings.receivers)
        settings.sensors_migrated = bool(settings.sensors)
    env_data = os.environ.get("STV_DATA_DIR")
    if env_data:
        settings.data_dir = Path(env_data)
        if "database" not in raw:
            settings.database = settings.data_dir / "stv.sqlite"
    return settings
