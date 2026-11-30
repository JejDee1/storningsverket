"""Open lookup tables for the hover card (aircraft type, ship type, flag) and map icon classes."""

import re
from pathlib import Path

from storningsverket import lookup

STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"


def test_aircraft_type_label_from_table_and_fallback():
    assert lookup.aircraft_type_label("A320") == "A320 – Airbus A320"
    assert lookup.aircraft_type_label("b738").startswith("B738 – Boeing 737")
    # unknown code: fall back to the feed's description, title-cased
    assert lookup.aircraft_type_label("ZZZ9", "SOME CUSTOM PLANE") == "ZZZ9 – Some Custom Plane"
    assert lookup.aircraft_type_label(None, None) is None


def test_tables_are_bundled_and_reasonably_complete():
    assert len(lookup.aircraft_types()) >= 150
    assert len(lookup.mid_table()) >= 120


def test_ship_type_labels_in_swedish():
    assert lookup.ship_type_label(70) == "Lastfartyg"
    assert lookup.ship_type_label(79) == "Lastfartyg"
    assert lookup.ship_type_label(71) == "Lastfartyg (farligt gods kat. A)"
    assert lookup.ship_type_label(80).startswith("Tankfartyg")
    assert lookup.ship_type_label(60).startswith("Passagerarfartyg")
    assert lookup.ship_type_label(30) == "Fiskefartyg"
    assert lookup.ship_type_label(52) == "Bogserbåt"
    assert lookup.ship_type_label(0) is None and lookup.ship_type_label("x") is None


def test_flag_from_mmsi_mid():
    assert lookup.flag_from_mmsi(265547250) == "Sverige"
    assert lookup.flag_from_mmsi("230123456") == "Finland"
    assert lookup.flag_from_mmsi("257000000") == "Norge"
    assert lookup.flag_from_mmsi("211000000") == "Tyskland"
    assert lookup.flag_from_mmsi("273000000") == "Ryssland"
    assert lookup.flag_from_mmsi("12345") is None
    assert lookup.flag_from_mmsi("002655000") is None  # coast station


def test_icon_class_from_type_then_category_then_desc():
    assert lookup.aircraft_icon("A388") == "heavy"
    assert lookup.aircraft_icon("A320") == "jet"
    assert lookup.aircraft_icon("C172") == "prop"
    assert lookup.aircraft_icon("AT76") == "prop"
    assert lookup.aircraft_icon("GLF6") == "bizjet"
    assert lookup.aircraft_icon("EC35") == "heli"
    assert lookup.aircraft_icon("EUFI") == "mil"
    assert lookup.aircraft_icon(None, "A5") == "heavy"
    assert lookup.aircraft_icon(None, "A7") == "heli"
    assert lookup.aircraft_icon(None, "B1") == "glider"
    assert lookup.aircraft_icon(None, "B6") == "uav"
    assert lookup.aircraft_icon(None, "C1") == "ground"
    assert lookup.aircraft_icon(None, None, "HELICOPTER") == "heli"
    assert lookup.aircraft_icon(None) == "unknown"
    for cls in lookup.ICON_CLASSES:
        assert cls in lookup.ICON_LABELS_SV


def test_enrich_adds_labels():
    ac = lookup.enrich_aircraft({"ac_type": "A320", "category": "A3"})
    assert ac["type_label"] == "A320 – Airbus A320" and ac["icon"] == "jet"
    v = lookup.enrich_vessel({"mmsi": 265547250, "ship_type": 70})
    assert v["ship_type_label"] == "Lastfartyg" and v["flag"] == "Sverige"


def test_frontend_icon_classes_match_backend():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    m = re.search(r"AC_ICON_CLASSES\s*=\s*\[([^\]]*)\]", js)
    assert m, "AC_ICON_CLASSES missing in app.js"
    front = re.findall(r"\"([a-z]+)\"", m.group(1))
    assert set(front) == set(lookup.ICON_CLASSES)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "Flygplanssymboler" in html
    legend = html.split('class="icon-legend"', 1)[1].split("</table>", 1)[0]
    assert legend.count("<tr>") == len(lookup.ICON_CLASSES)  # one legend row per icon class
