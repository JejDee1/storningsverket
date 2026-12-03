from storningsverket.roles import aircraft_role, specific_aircraft_role, vessel_role

def test_p8_and_korpen():
    assert specific_aircraft_role("P8", "POSEIDON", "NOWAY", "Royal Norwegian Air Force") == "P-8 Poseidon"
    assert specific_aircraft_role("GLF4", "S 102B Korpen", "SVF123", "Flygvapnet") == "S 102B Korpen"
    # civil Gulfstream is not tagged
    assert specific_aircraft_role("GLF5", "Gulfstream V", "N123AB", "NetJets") is None

def test_kbv_vessel():
    r = vessel_role({"name": "KBV 001", "callsign": "KBV001", "ship_type": 55})
    assert r["authority_kind"] == "Kustbevakningen" and r["is_authority"]
