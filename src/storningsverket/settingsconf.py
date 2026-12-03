"""INSTÄLLNINGAR: AIS keys and optional own receivers, changed from the dashboard.

* Keys go to keys.json via keystore (never into config.yaml, never returned).
* Sensors (own receivers, any number) are written as a top-level ``sensors:`` list in the
  user's config.yaml (text edit of that block only; comments elsewhere stay) and the
  readers are restarted at once - no app restart. An old ``receivers:`` block (v0.3.1/0.3.2)
  is converted to ``sensors:`` on start, with a backup of the file.
"""

from __future__ import annotations

import os
import re
from typing import Any

import yaml

from storningsverket.config import ReceiverInput, SensorConfig, Settings
from storningsverket.homeconf import config_write_path
from storningsverket.receivers.manager import ReceiverError, validate_input, validate_sensors


def _block_re(key: str) -> re.Pattern[str]:
    return re.compile(rf"(?m)^{re.escape(key)}:[^\n]*\n(?:(?:[ \t]+[^\n]*|[ \t]*)\n)*")


def rewrite_block(text: str, key: str, block: str, comment: str = "") -> str:
    if text and not text.endswith("\n"):
        text += "\n"
    m = _block_re(key).search(text)
    if m:
        tail = m.group(0)[len(m.group(0).rstrip("\n \t")):]
        return text[: m.start()] + block + ("\n" if tail.count("\n") > 1 else "") + text[m.end():]
    return text + ("\n" + comment + "\n" if comment else "\n") + block


def _q(v: str) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def receivers_block(adsb: dict[str, Any], ais: dict[str, Any]) -> str:
    out = ["receivers:"]
    for fam, d in (("adsb", adsb), ("ais", ais)):
        out.append(f"  {fam}:")
        out.append(f"    kind: {d['kind']}")
        out.append(f"    host: {_q(d['host'])}")
        out.append(f"    port: {int(d['port'])}")
        out.append(f"    url: {_q(d.get('url') or '')}")
        out.append(f"    position: {d.get('position') or 'hem'}   # hem = samma som pejlplatsen (följer den), egen = egen sensorplats nedan")
        if d.get("position") == "egen":
            out.append(f"    name: {_q(d.get('name') or '')}")
            out.append(f"    lat: {d['lat']}")
            out.append(f"    lon: {d['lon']}")
        if d.get("alt_m") is not None:
            out.append(f"    alt_m: {d['alt_m']}")
    return "\n".join(out) + "\n"


SENSORS_COMMENT = ("# Sensorer = egna mottagare, hur många som helst (INSTÄLLNINGAR → SENSORER).\n"
                   "# kind: beast | sbs | json | nmea-tcp | nmea-udp | av;  position: hem = samma som pejlplatsen, egen = place_name/lat/lon")


def sensors_block(items: list[dict[str, Any]]) -> str:
    if not items:
        return "sensors: []\n"
    out = ["sensors:"]
    for d in items:
        out.append(f"  - id: {_q(d['id'])}")
        out.append(f"    name: {_q(d.get('name') or '')}")
        out.append(f"    kind: {d['kind']}")
        out.append(f"    host: {_q(d.get('host') or '127.0.0.1')}")
        out.append(f"    port: {int(d.get('port') or 0)}")
        if d.get("url"):
            out.append(f"    url: {_q(d['url'])}")
        out.append(f"    position: {d.get('position') or 'hem'}")
        if d.get("position") == "egen":
            out.append(f"    place_name: {_q(d.get('place_name') or '')}")
            out.append(f"    lat: {d['lat']}")
            out.append(f"    lon: {d['lon']}")
        if d.get("alt_m") is not None:
            out.append(f"    alt_m: {d['alt_m']}")
        if d.get("kind") == "gnss":
            if d.get("device"):
                out.append(f"    device: {_q(d['device'])}")
            out.append(f"    baud: {int(d.get('baud') or 115200)}")
    return "\n".join(out) + "\n"


def _config_text(settings: Settings) -> tuple[Any, str]:
    path = config_write_path(settings)
    if path.is_file():
        return path, path.read_text(encoding="utf-8")
    if settings.config_path is not None and settings.config_path.is_file():
        return path, settings.config_path.read_text(encoding="utf-8")
    return path, ""


def save_sensors(settings: Settings, items_raw: Any, *, persist: bool = True) -> dict[str, Any]:
    """Validate and store the whole sensor list (any length). Writes ``sensors:`` and drops an old
    ``receivers:`` block in the same edit, then verifies the file reads back the same."""
    items = validate_sensors(items_raw)
    path = None
    if persist:
        path, text = _config_text(settings)
        new = rewrite_block(text, "sensors", sensors_block(items), SENSORS_COMMENT)
        if _block_re("receivers").search(new):
            new = _block_re("receivers").sub("", new, count=1)
        got = (yaml.safe_load(new) or {}).get("sensors") or []
        if len(got) != len(items) or any(
            str(g.get("id")) != w["id"] or str(g.get("kind")) != w["kind"] or int(g.get("port") or 0) != w["port"]
            or str(g.get("position") or "hem") != w["position"]
            or (w["position"] == "egen" and (float(g.get("lat")) != w["lat"] or float(g.get("lon")) != w["lon"]))
            for g, w in zip(got, items)
        ):
            raise ReceiverError("Kunde inte skriva sensorerna i config.yaml.")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, path)
        settings.config_path = path
    settings.sensors = [SensorConfig(**{k: v for k, v in d.items() if k in SensorConfig.__dataclass_fields__}) for d in items]
    settings.sensors_migrated = False
    return {"sensors": items, "config_path": str(path) if path else None}


def persist_migration(settings: Settings) -> str | None:
    """Start-up: an old ``receivers:`` block was read into ``settings.sensors``. Write it back as a
    ``sensors:`` list (backup of the old file first). Returns the backup path, or None."""
    from dataclasses import asdict

    if not settings.sensors_migrated:
        return None
    path, text = _config_text(settings)
    if not text:
        return None
    bak = path.with_name(path.name + ".fore-0.4.0.bak")
    if not bak.exists():
        bak.write_text(text, encoding="utf-8")
    save_sensors(settings, [asdict(s) for s in settings.sensors])
    return str(bak)


def save_receivers(settings: Settings, adsb_raw: dict[str, Any], ais_raw: dict[str, Any], *, persist: bool = True) -> dict[str, Any]:
    """Old two-receiver form (API of v0.3.1/0.3.2): sets the sensors with id 'adsb' and 'ais' in the list,
    leaves every other sensor alone."""
    from dataclasses import asdict

    adsb = validate_input("adsb", adsb_raw or {})
    ais = validate_input("ais", ais_raw or {})
    items = [asdict(s) for s in settings.sensors]
    for sid, d, kmap in (("adsb", adsb, {}), ("ais", ais, {"tcp": "nmea-tcp", "udp": "nmea-udp"})):
        entry = {"id": sid, "name": "ADS-B-sensor" if sid == "adsb" else "AIS-sensor", "kind": kmap.get(d["kind"], d["kind"]),
                 "host": d["host"], "port": d["port"], "url": d["url"], "position": d["position"], "place_name": d.get("name") or "",
                 "lat": d["lat"], "lon": d["lon"], "alt_m": d["alt_m"]}
        idx = next((i for i, x in enumerate(items) if x["id"] == sid), None)
        if idx is None:
            if entry["kind"] != "av" or entry["position"] == "egen":
                items.append(entry)
        else:
            items[idx] = {**items[idx], **{k: v for k, v in entry.items() if k != "name"}}
    res = save_sensors(settings, items, persist=persist)
    return {"adsb": adsb, "ais": ais, **res}


def public_settings(settings: Settings) -> dict[str, Any]:
    from dataclasses import asdict

    from storningsverket.keystore import keys_path, public_status
    from storningsverket.receivers.manager import DEFAULT_JSON_URL, KIND_LABEL, get_manager, sensors

    mgr = get_manager()
    return {
        "keys": public_status(settings),
        "keys_file": str(keys_path(settings)),
        "sensor_config": [asdict(sc) for sc in settings.sensors],
        "sensors": sensors(settings, mgr),
        "sensor_summary": (mgr.status() if mgr else {"n": len(settings.sensors)}) | {"sensors": None},
        "home": {"name": settings.home.name, "lat": settings.home.lat, "lon": settings.home.lon},
        "defaults": {"ports": {"beast": 30005, "sbs": 30003, "nmea-tcp": 10110, "nmea-udp": 10110}, "json_url": DEFAULT_JSON_URL,
                     "kinds": KIND_LABEL},
        "config_path": str(config_write_path(settings)),
    }


SOURCES = {
    "aisstream": ("aisstream_key",),
    "barentswatch": ("barentswatch_client_id", "barentswatch_client_secret"),
    "aishub": ("aishub_username",),
    "x": ("x_bearer_token",),
}


def test_source(settings: Settings, source: str, values: dict[str, Any] | None = None, *, connect=None, client=None) -> dict[str, Any]:
    """Try a key (typed in the dialog, else the saved/env one). Never echoes the key."""
    from storningsverket.keystore import get as get_key

    if source not in SOURCES:
        return {"ok": False, "detail": "Okänd källa."}
    values = values or {}
    vals = {f: (str(values.get(f) or "").strip() or get_key(settings, f)) for f in SOURCES[source]}
    if not all(vals.values()):
        return {"ok": False, "detail": "Ingen nyckel att testa – skriv in den först."}
    try:
        if source == "aisstream":
            return _test_aisstream(settings, vals["aisstream_key"], connect=connect)
        if source == "barentswatch":
            return _test_barentswatch(settings, vals, client=client)
        if source == "x":
            return _test_x_bearer(settings, vals["x_bearer_token"], client=client)
        return _test_aishub(settings, vals["aishub_username"], client=client)
    except TimeoutError:
        return {"ok": False, "detail": "Ingen kontakt inom tidsgränsen – aisstream.io svarar ibland mycket långsamt. "
                "Nyckeln kan ändå vara rätt: spara den, programmet fortsätter försöka i bakgrunden."
                if source == "aisstream" else "Ingen kontakt inom tidsgränsen."}
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        for v in vals.values():
            msg = msg.replace(v, "•••")
        return {"ok": False, "detail": f"Fel: {type(exc).__name__}: {msg[:160]}"}


def _test_aisstream(settings: Settings, key: str, *, connect=None, seconds: float = 20.0) -> dict[str, Any]:
    import json
    import time

    from storningsverket.ais.aisstream import AISSTREAM_URL, _default_connect, bbox, subscription

    ws = (connect or _default_connect)(AISSTREAM_URL)
    try:
        ws.send(subscription(key, bbox(settings)))
        deadline = time.monotonic() + seconds
        n = 0
        while time.monotonic() < deadline:
            try:
                text = ws.recv(timeout=max(0.1, deadline - time.monotonic()))
            except TimeoutError:
                break
            except Exception:  # noqa: BLE001 - server closed: invalid key
                return {"ok": False, "detail": "aisstream.io stängde anslutningen – nyckeln är troligen ogiltig."}
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            try:
                ev = json.loads(text)
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("error"):
                return {"ok": False, "detail": "aisstream.io: " + str(ev["error"]).replace(key, "•••")[:140]}
            n += 1
            if n >= 3:
                break
    finally:
        try:
            ws.close()
        except Exception:  # noqa: BLE001
            pass
    if n:
        return {"ok": True, "detail": f"OK: aisstream.io svarar ({n} AIS-meddelanden inom {seconds:.0f} s)."}
    return {"ok": False, "detail": "Ansluten men inga meddelanden inom %.0f s – prova igen om en stund." % seconds}


def _test_barentswatch(settings: Settings, vals: dict[str, str], *, client=None) -> dict[str, Any]:
    import httpx

    from storningsverket.ais.keyed import BW_TOKEN_URL

    own = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        r = client.post(BW_TOKEN_URL, data={"client_id": vals["barentswatch_client_id"], "client_secret": vals["barentswatch_client_secret"],
                                            "scope": "ais", "grant_type": "client_credentials"})
    finally:
        if own:
            client.close()
    if r.status_code == 200 and (r.json() or {}).get("access_token"):
        return {"ok": True, "detail": "OK: BarentsWatch godkände klient-id och hemlighet (AIS-behörighet)."}
    return {"ok": False, "detail": f"BarentsWatch nekade ({r.status_code}). Kontrollera klient-id, hemlighet och att klienten har AIS-åtkomst."}


def _test_aishub(settings: Settings, user: str, *, client=None) -> dict[str, Any]:
    import httpx

    from storningsverket.ais.keyed import AISHUB_URL

    own = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        r = client.get(AISHUB_URL, params={"username": user, "format": 1, "output": "json", "compress": 0,
                                           "latmin": 57, "latmax": 58, "lonmin": 11, "lonmax": 12})
    finally:
        if own:
            client.close()
    if r.status_code != 200:
        return {"ok": False, "detail": f"AISHub svarade {r.status_code}."}
    body = r.json()
    head = body[0] if isinstance(body, list) and body else {}
    if head.get("ERROR"):
        return {"ok": False, "detail": "AISHub: " + str(head.get("ERROR_MESSAGE") or "fel").replace(user, "•••")[:140]}
    n = len(body[1]) if isinstance(body, list) and len(body) > 1 else 0
    return {"ok": True, "detail": f"OK: AISHub svarar ({n} fartyg i testrutan). Högst en hämtning per minut."}


def set_sensor_position(settings: Settings, sensor_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Move one sensor (from the map menu or the dialog). follow=true -> back to 'samma som pejlplats'.
    ``sensor_id`` may also be 'adsb'/'ais' (old clients): the first sensor of that family.
    new=true adds a sensor at the place (kind from the body, default AV) and returns its id."""
    from dataclasses import asdict

    items = [asdict(s) for s in settings.sensors]
    if body.get("new"):
        tgt = {"id": "", "name": str(body.get("name") or ""), "kind": str(body.get("kind") or "av"), "host": "127.0.0.1", "port": 0, "url": ""}
        items.append(tgt)
    else:
        tgt = next((x for x in items if x["id"] == sensor_id), None)
        if tgt is None and sensor_id in ("adsb", "ais"):
            from storningsverket.config import sensor_family

            tgt = next((x for x in items if sensor_family(x["kind"]) == sensor_id), None)
        if tgt is None:
            raise ReceiverError("Okänd sensor.")
    if body.get("follow"):
        tgt.update(position="hem", place_name="", lat=None, lon=None)
    else:
        tgt.update(position="egen", lat=body.get("lat"), lon=body.get("lon"))
        if body.get("place_name") is not None:
            tgt["place_name"] = body.get("place_name")
        if body.get("alt_m") is not None:
            tgt["alt_m"] = body.get("alt_m")
    if "kind" in body and not body.get("new"):
        tgt["kind"] = body["kind"]
    res = save_sensors(settings, items)
    res["id"] = res["sensors"][items.index(tgt)]["id"]
    return res


def remove_sensor(settings: Settings, sensor_id: str) -> dict[str, Any]:
    from dataclasses import asdict

    items = [asdict(s) for s in settings.sensors]
    keep = [x for x in items if x["id"] != sensor_id]
    if len(keep) == len(items):
        raise ReceiverError("Okänd sensor.")
    return save_sensors(settings, keep)


def _test_x_bearer(settings, token: str, *, client=None) -> dict:
    """Ping X recent-search with a 1-result query. Never echoes the token."""
    import httpx
    token = (token or "").strip()
    if len(token) < 20:
        return {"ok": False, "detail": "Tokenen ser för kort ut."}
    own = client is None
    client = client or httpx.Client(timeout=15.0, follow_redirects=True)
    try:
        r = client.get(
            "https://api.x.com/2/tweets/search/recent",
            params={"query": "GNSS", "max_results": "10"},
            headers={"Authorization": f"Bearer {token}", "User-Agent": "Storningsverket/Pejl-m26"},
        )
        if r.status_code == 401:
            return {"ok": False, "detail": "X avvisade tokenen (401)."}
        if r.status_code == 403:
            return {"ok": False, "detail": "X nekade åtkomst (403) — saknas rättighet för recent search?"}
        if r.status_code >= 400:
            return {"ok": False, "detail": f"X API svarade {r.status_code}."}
        return {"ok": True, "detail": "X API-tokenen fungerar."}
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).replace(token, "•••")
        return {"ok": False, "detail": f"Kunde inte nå X: {msg[:160]}"}
    finally:
        if own:
            client.close()
