"""INSTÄLLNINGAR: AIS keys and optional own receivers, changed from the dashboard.

* Keys go to keys.json via keystore (never into config.yaml, never returned).
* Receivers are written as a top-level ``receivers:`` block in the user's
  config.yaml (text edit of that block only; comments elsewhere stay) and the
  readers are restarted at once - no app restart.
"""

from __future__ import annotations

import os
import re
from typing import Any

import yaml

from storningsverket.config import ReceiverInput, Settings
from storningsverket.homeconf import config_write_path
from storningsverket.receivers.manager import ReceiverError, validate_input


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


def save_receivers(settings: Settings, adsb_raw: dict[str, Any], ais_raw: dict[str, Any], *, persist: bool = True) -> dict[str, Any]:
    adsb = validate_input("adsb", adsb_raw or {})
    ais = validate_input("ais", ais_raw or {})
    path = None
    if persist:
        path = config_write_path(settings)
        if path.is_file():
            text = path.read_text(encoding="utf-8")
        elif settings.config_path is not None and settings.config_path.is_file():
            text = settings.config_path.read_text(encoding="utf-8")
        else:
            text = ""
        new = rewrite_block(text, "receivers", receivers_block(adsb, ais), "# Sensorer = egna mottagare (satta i INSTÄLLNINGAR); position hem = samma som pejlplatsen")
        got = (yaml.safe_load(new) or {}).get("receivers") or {}
        for fam, want in (("adsb", adsb), ("ais", ais)):
            g = got.get(fam) or {}
            if (str(g.get("kind")) != want["kind"] or str(g.get("host")) != want["host"] or int(g.get("port") or 0) != want["port"]
                    or str(g.get("position") or "hem") != want["position"]
                    or (want["position"] == "egen" and (float(g.get("lat")) != want["lat"] or float(g.get("lon")) != want["lon"]))):
                raise ReceiverError("Kunde inte skriva mottagarinställningarna i config.yaml.")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, path)
        settings.config_path = path
    settings.receivers.adsb = ReceiverInput(**adsb)
    settings.receivers.ais = ReceiverInput(**ais)
    return {"adsb": adsb, "ais": ais, "config_path": str(path) if path else None}


def public_settings(settings: Settings) -> dict[str, Any]:
    from dataclasses import asdict

    from storningsverket.keystore import keys_path, public_status
    from storningsverket.receivers.manager import DEFAULT_JSON_URL, DEFAULT_PORTS, get_manager, receiver_position

    mgr = get_manager()
    return {
        "keys": public_status(settings),
        "keys_file": str(keys_path(settings)),
        "receivers": {"adsb": asdict(settings.receivers.adsb), "ais": asdict(settings.receivers.ais)},
        "receiver_positions": {f: receiver_position(settings, asdict(getattr(settings.receivers, f)), f) for f in ("adsb", "ais")},
        "home": {"name": settings.home.name, "lat": settings.home.lat, "lon": settings.home.lon},
        "receiver_status": mgr.status() if mgr else None,
        "defaults": {"ports": DEFAULT_PORTS, "json_url": DEFAULT_JSON_URL},
        "config_path": str(config_write_path(settings)),
    }


SOURCES = {
    "aisstream": ("aisstream_key",),
    "barentswatch": ("barentswatch_client_id", "barentswatch_client_secret"),
    "aishub": ("aishub_username",),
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


def set_sensor_position(settings: Settings, family: str, body: dict[str, Any]) -> dict[str, Any]:
    """Move one sensor (from the map or the dialog). follow=true -> back to 'samma som pejlplats'."""
    from dataclasses import asdict

    if family not in ("adsb", "ais"):
        raise ReceiverError("Okänd sensor.")
    cur = {f: asdict(getattr(settings.receivers, f)) for f in ("adsb", "ais")}
    tgt = cur[family]
    if body.get("follow"):
        tgt.update(position="hem", name="", lat=None, lon=None)
    else:
        tgt.update(position="egen", lat=body.get("lat"), lon=body.get("lon"))
        if body.get("name") is not None:
            tgt["name"] = body.get("name")
        if body.get("alt_m") is not None:
            tgt["alt_m"] = body.get("alt_m")
    if "kind" in body:
        tgt["kind"] = body["kind"]
    return save_receivers(settings, cur["adsb"], cur["ais"])
