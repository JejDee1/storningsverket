"""First-run wizard facts and skip flag. No secrets are stored here."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from storningsverket.config import Settings

# aisstream.io shuts down 31 Dec 2026 UTC; new signup already disabled.
AISSTREAM_SHUTDOWN = "2026-12-31T23:59:59Z"

WIZARD_FACTS: dict[str, Any] = {
    "adsb": [
        {
            "id": "adsb.fi",
            "label": "adsb.fi",
            "key": False,
            "detail": "Ingen nyckel. Personligt/icke-kommersiellt bruk, högst 1 anrop per sekund.",
            "url": "https://adsb.fi/",
        },
        {
            "id": "airplanes.live",
            "label": "airplanes.live",
            "key": False,
            "detail": "Ingen nyckel. Används som kompletterande ADS-B-källa.",
            "url": "https://airplanes.live/",
        },
        {
            "id": "adsb.lol",
            "label": "adsb.lol",
            "key": "optional",
            "detail": "Valfri nyckel ger högre gräns. Skapas på adsb.lol/mmb.",
            "url": "https://www.adsb.lol/mmb",
        },
        {
            "id": "opensky",
            "label": "OpenSky",
            "key": "oauth",
            "detail": "OAuth2-klient med knappa krediter. Bara som reserv, inte i förstahandsvägen.",
            "url": "https://opensky-network.org/",
        },
    ],
    "ais": [
        {
            "id": "digitraffic",
            "label": "Digitraffic (Finland)",
            "key": False,
            "detail": "Ingen nyckel. STV sänder huvudet Digitraffic-User: Storningsverket/Pejl m/26. Licens CC BY 4.0. Täcker i huvudsak Östersjön, Bottniska viken och Finska viken.",
            "url": "https://www.digitraffic.fi/en/marine-traffic/",
        },
        {
            "id": "kystverket",
            "label": "Kystverket (Norge)",
            "key": False,
            "detail": "Ingen nyckel. Öppen TCP-ström 153.44.253.27 port 5631 (NLOD). Kan blockeras av brandvägg. Täcker Norges kust, Skagerrak och Nordsjön vid Norge.",
            "url": "https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/",
        },
        {
            "id": "barentswatch",
            "label": "BarentsWatch",
            "key": True,
            "detail": "Reserv om port 5631 är blockerad. OpenID-klient (id + hemlighet) från barentswatch.no/minside/, behörighet ais. Norsk kust.",
            "url": "https://www.barentswatch.no/minside/",
            "fields": ["barentswatch_client_id", "barentswatch_client_secret"],
        },
        {
            "id": "aisstream",
            "label": "aisstream.io",
            "key": True,
            "detail": "STÄNGS 31 december 2026 (UTC). Nya nycklar kan inte längre skapas; befintliga fungerar till dess. Efter det behövs AISHub eller en egen station för väst- och sydkusten.",
            "url": "https://aisstream.io/documentation",
            "shutdown": AISSTREAM_SHUTDOWN,
            "fields": ["aisstream_key"],
            "warning": True,
        },
        {
            "id": "aishub",
            "label": "AISHub",
            "key": True,
            "detail": "Gratis för den som delar data från en egen mottagare. Användarnamn efter godkänd station. Högst en hämtning per minut. Data: AISHub contributors.",
            "url": "https://www.aishub.net/join-us",
            "fields": ["aishub_username"],
        },
    ],
    "station": {
        "title": "Bygg en egen AIS-station",
        "body": (
            "En enkel station räcker för väst- och sydkusten när aisstream.io stängs. "
            "Köp en RTL-SDR (t.ex. RTL-SDR Blog V4) och en AIS-antenn för 162 MHz. "
            "Räkna med ungefär 1 000–2 500 kr. Kör det fria programmet AIS-catcher, "
            "som kan skicka NMEA över TCP eller UDP och JSON över HTTP — det lägger du in som en sensor i STV. "
            "Dela samma ström till AISHub (https://www.aishub.net/join-us). Efter ungefär sju dagars god kvalitet "
            "får du ett användarnamn som du skriver in här eller under INSTÄLLNINGAR. "
            "Kredit: Data: AISHub contributors."
        ),
        "links": [
            {"label": "AISHub – gå med", "url": "https://www.aishub.net/join-us"},
            {"label": "AIS-catcher", "url": "https://github.com/jvde-github/AIS-catcher"},
        ],
    },
}


def wizard_flag_path(settings: Settings) -> Path:
    return Path(settings.resolved_data_dir) / "wizard_done"


def is_fresh_profile(settings: Settings) -> bool:
    """True when this looks like a first start, not an upgrade with existing data or keys."""
    if wizard_flag_path(settings).is_file():
        return False
    # existing keys or a used database → upgrade, don't force the wizard
    try:
        from storningsverket.keystore import get as get_key
        if get_key(settings, "aisstream_key") or get_key(settings, "aishub_username") or (
            get_key(settings, "barentswatch_client_id") and get_key(settings, "barentswatch_client_secret")
        ):
            return False
    except Exception:
        pass
    db = Path(settings.db_path)
    if db.is_file() and db.stat().st_size > 8192:
        return False
    if settings.sensors:
        return False
    return True


# Freshness decided once when the app starts: the database grows within seconds of the
# first ingest, so a later check would wrongly treat a brand-new install as an upgrade.
_FRESH_AT_START: dict[str, bool] = {}


def remember_start(settings: Settings) -> None:
    _FRESH_AT_START[str(wizard_flag_path(settings))] = is_fresh_profile(settings)


def needed(settings: Settings) -> bool:
    if wizard_flag_path(settings).is_file():
        return False
    cached = _FRESH_AT_START.get(str(wizard_flag_path(settings)))
    return cached if cached is not None else is_fresh_profile(settings)


def mark_done(settings: Settings) -> None:
    p = wizard_flag_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("1\n", encoding="utf-8")


def payload(settings: Settings, *, force: bool = False) -> dict[str, Any]:
    return {
        "needed": needed(settings) or force,
        "facts": WIZARD_FACTS,
        "aisstream_shutdown": AISSTREAM_SHUTDOWN,
        "skip_ok": True,
    }
