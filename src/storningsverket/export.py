"""GeoJSON and KML export of the current local picture."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any
def _pt(lon: float, lat: float) -> dict[str, Any]:
    return {"type": "Point", "coordinates": [lon, lat]}


def build_geojson(
    *,
    hexes: list[dict[str, Any]],
    aircraft: list[dict[str, Any]],
    vessels: list[dict[str, Any]] | None = None,
    localizations: list[dict[str, Any]] | None = None,
    notams: list[dict[str, Any]] | None = None,
    hex_feature,
) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    for hx in hexes:
        feat = hex_feature(hx)
        feat.setdefault("properties", {})["layer"] = "hex"
        features.append(feat)
    for ac in aircraft:
        if ac.get("lat") is None or ac.get("lon") is None:
            continue
        props = {k: ac[k] for k in ac if k in {"icao", "flight", "nic", "nac_p", "degraded", "source"}}
        props["layer"] = "aircraft"
        features.append({"type": "Feature", "properties": props, "geometry": _pt(ac["lon"], ac["lat"])})
    for vs in vessels or []:
        if vs.get("lat") is None or vs.get("lon") is None:
            continue
        props = {k: vs[k] for k in vs if k in {"mmsi", "name", "source", "sog"}}
        props["layer"] = "vessel"
        features.append({"type": "Feature", "properties": props, "geometry": _pt(vs["lon"], vs["lat"])})
    for loc in localizations or []:
        if loc.get("lat") is None or loc.get("lon") is None:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {"layer": "localization", "method": loc.get("method"), "n_samples": loc.get("n_samples")},
                "geometry": _pt(loc["lon"], loc["lat"]),
            }
        )
    for n in notams or []:
        if n.get("lat") is None or n.get("lon") is None:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {"layer": "notam", "notam_id": n.get("notam_id"), "gnss_related": n.get("gnss_related")},
                "geometry": _pt(n["lon"], n["lat"]),
            }
        )
    return {"type": "FeatureCollection", "features": features}


def geojson_to_kml(fc: dict[str, Any], *, name: str = "Storningsverket") -> str:
    kml = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    doc = ET.SubElement(kml, "Document")
    ET.SubElement(doc, "name").text = name
    for feat in fc.get("features") or []:
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        pm = ET.SubElement(doc, "Placemark")
        title = str(props.get("layer") or "feature")
        ident = props.get("icao") or props.get("mmsi") or props.get("notam_id") or props.get("method") or props.get("h3_cell") or ""
        ET.SubElement(pm, "name").text = f"{title} {ident}".strip()
        if geom.get("type") == "Point":
            coords = geom.get("coordinates") or []
            if len(coords) >= 2:
                p = ET.SubElement(pm, "Point")
                ET.SubElement(p, "coordinates").text = f"{coords[0]},{coords[1]},0"
        elif geom.get("type") == "Polygon":
            rings = geom.get("coordinates") or []
            if rings:
                poly = ET.SubElement(pm, "Polygon")
                outer = ET.SubElement(poly, "outerBoundaryIs")
                lr = ET.SubElement(outer, "LinearRing")
                ET.SubElement(lr, "coordinates").text = " ".join(
                    f"{c[0]},{c[1]},0" for c in rings[0] if len(c) >= 2
                )
    xml = ET.tostring(kml, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml
