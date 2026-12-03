from storningsverket.places import nearest_place, place_phrase

def test_nearest_goteborg():
    p = nearest_place(57.71, 11.97)
    assert p and p["name"] == "Göteborg" and p["km"] < 5

def test_phrase_fotskal_area():
    s = place_phrase(57.533, 12.45)
    assert "Fotskäl" in s
