"""Shared keyword lists for matching OSINT items to GNSS / disturbance events."""

from __future__ import annotations

GNSS_TERMS = (
    "gps-störning", "gps storning", "gpsstörning", "gnss-störning",
    "gps jamming", "gps jammer", "gnss jam", "gnss interference",
    "gps interference", "jamming", "störsändare", "storsandare",
    "navigationsstörning", "navigationsvarning", "raim", "gnss outage",
    "gps outage", "spoofing", "gnss spoof", "gps spoof",
    "interference to gnss", "loss of gps", "gps lost", "no gps",
    "skjutområde", "firing area", "danger area", "notam",
)

# Broader news terms — still must hit at least one to enter the panel.
NEWS_TERMS = GNSS_TERMS + (
    "kustbevakningen", "försvarsmakten", "forsvarsmakten",
    "gps", "gnss",
    # neighbouring languages: fi, da/no, et, lv, lt, pl
    "gps-häirin", "gps-häiriö", "paikannushäiri", "gps-forstyrr", "gps-støj", "gps-segami",
    "gps traucēj", "gps trikd", "zakłócenia gps", "zakłócenia sygnału gps",
)


def matches(text: str, terms: tuple[str, ...] = GNSS_TERMS) -> list[str]:
    low = (text or "").casefold()
    return [t for t in terms if t in low]
