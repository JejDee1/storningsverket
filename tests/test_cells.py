"""Tests for the gpsjam / Arvidsson-style rectangular cell aggregator."""

from storningsverket.gnss.cells import aggregate, cell_key, level


def test_cell_key_roughly_square():
    assert cell_key(59.3, 18.0, 0.5) == cell_key(59.4, 18.2, 0.5)
    assert cell_key(59.3, 18.0, 0.5) != cell_key(59.6, 18.0, 0.5)


def test_levels():
    assert level(0.0) == "låg"
    assert level(0.019) == "låg"
    assert level(0.02) == "medel"
    assert level(0.10) == "medel"
    assert level(0.1001) == "hög"


def test_aggregate_unique_aircraft_ratio():
    history = [
        (1, "A", 57.70, 12.40, 0, 0, 1, "F1"),
        (1, "B", 57.71, 12.41, 0, 0, 1, "F2"),
        (1, "A", 57.705, 12.405, 0, 0, 1, "F1"),  # same aircraft, extra position
        (1, "C", 59.33, 18.07, 8, 9, 0, "GOOD"),
    ]
    cells = aggregate(history, 0.5)
    top = cells[0]
    assert top["ratio"] == 1.0
    assert top["level"] == "hög"
    assert top["aircraft"] == 2
    assert top["aircraft_flagged"] == 2
    assert top["positions"] == 3
    clean = [c for c in cells if c["aircraft_flagged"] == 0]
    assert clean and clean[0]["aircraft"] == 1 and clean[0]["level"] == "låg"
