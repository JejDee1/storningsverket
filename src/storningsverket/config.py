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
    crosscheck: CrosscheckConfig = field(default_factory=CrosscheckConfig)
    notifications: NotifyConfig = field(default_factory=NotifyConfig)
    reports: ReportConfig = field(default_factory=ReportConfig)
    coverage: CoverageConfig = field(default_factory=CoverageConfig)
    receivers: ReceiversConfig = field(default_factory=ReceiversConfig)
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
        yellow_pct=float(agg.get("yellow_pct", 2.0)),
        red_pct=float(agg.get("red_pct", 10.0)),
    )
    spoof = raw.get("spoofing") or {}
    settings.spoofing = _dataclass_from(SpoofConfig, spoof)
    settings.crosscheck = _dataclass_from(CrosscheckConfig, raw.get("crosscheck") or {})
    settings.notifications = _dataclass_from(NotifyConfig, raw.get("notifications") or {})
    settings.reports = _dataclass_from(ReportConfig, raw.get("reports") or {})
    cov = raw.get("coverage") or {}
    settings.coverage = _dataclass_from(CoverageConfig, cov)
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
    env_data = os.environ.get("STV_DATA_DIR")
    if env_data:
        settings.data_dir = Path(env_data)
        if "database" not in raw:
            settings.database = settings.data_dir / "stv.sqlite"
    return settings
