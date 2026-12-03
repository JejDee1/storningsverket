"""F6: own GNSS sensor (u-blox UBX + NMEA) parsing, events, manager input and LARM."""

import socket
import threading
import time

from storningsverket.receivers.gnss import (
    GnssState, UbxParser, mon_hw, mon_rf, nav_pvt, nav_sat, nmea,
)


def _feed(st, data):
    st.feed_bytes(data, UbxParser(), [b""])


def test_ubx_nav_pvt_fix_and_loss_event():
    evs = []
    st = GnssState(on_event=evs.append)
    _feed(st, nav_pvt(58.35, 11.92, 45.0, fix=True))
    assert st.fix is True and abs(st.lat - 58.35) < 1e-6 and abs(st.alt_m - 45.0) < 0.01
    _feed(st, nav_pvt(58.35, 11.92, 45.0, fix=False))
    assert st.fix is False
    assert [e["kind"] for e in evs] == ["fix_loss"]
    _feed(st, nav_pvt(58.35, 11.92, 45.0, fix=True))
    assert evs[-1]["kind"] == "fix_back"


def test_ubx_nav_sat_cno_per_constellation_and_drop():
    evs = []
    st = GnssState(on_event=evs.append)
    _feed(st, nav_pvt(58.0, 12.0, 10, fix=True))
    for _ in range(5):
        _feed(st, nav_sat([(0, 3, 44), (0, 7, 42), (2, 4, 40), (6, 2, 38)]))
    snap = st.snapshot()
    assert snap["cno"]["GPS"] == 43.0 and "Galileo" in snap["cno"] and "GLONASS" in snap["cno"]
    _feed(st, nav_sat([(0, 3, 22), (0, 7, 20)]))
    assert any(e["kind"] == "cno_drop" for e in evs)


def test_ubx_mon_hw_and_mon_rf_jamming():
    evs = []
    st = GnssState(on_event=evs.append)
    _feed(st, mon_hw(12, 1))
    assert st.jam_ind == 12 and st.jam_state == 1 and not evs
    _feed(st, mon_hw(230, 3))
    assert evs[-1]["kind"] == "jamming"
    _feed(st, mon_rf([(1, 10)]))
    assert evs[-1]["kind"] == "jamming_end"
    _feed(st, mon_rf([(2, 40), (1, 5)]))
    assert st.jam_state == 2 and evs[-1]["kind"] == "jamming"


def test_nmea_gga_rmc_gsv_and_bad_checksum():
    evs = []
    st = GnssState(on_event=evs.append)
    data = (nmea("GPGGA,120000.00,5821.0000,N,01155.2000,E,1,08,0.9,45.0,M,35.0,M,,")
            + nmea("GPGSV,1,1,03,03,45,180,44,07,40,120,40,16,30,200,42")
            + "$GPGGA,broken*00\r\n").encode()
    _feed(st, data)
    assert st.fix is True and abs(st.lat - 58.35) < 1e-4 and abs(st.lon - 11.92) < 1e-4
    assert st.cno["GPS"] == [44.0, 40.0, 42.0]
    _feed(st, nmea("GPRMC,120001.00,V,5821.0000,N,01155.2000,E,0.0,0.0,031226,,,A").encode())
    assert st.fix is False and evs[-1]["kind"] == "fix_loss"


def test_mixed_stream_split_across_chunks():
    st = GnssState()
    ubx = UbxParser()
    tail = [b""]
    blob = nmea("GPGGA,120000.00,5821.0000,N,01155.2000,E,1,08,0.9,45.0,M,35.0,M,,").encode() + nav_pvt(58.35, 11.92, 45, fix=True) + mon_hw(20, 1) + b"\xb5\x62\x01\x07\x05\x00junk"
    for i in range(0, len(blob), 7):
        st.feed_bytes(blob[i:i + 7], ubx, tail)
    assert st.fix is True and st.jam_ind == 20
    assert st.n_msgs >= 3


def test_manager_gnss_input_over_tcp_stores_events(tmp_path):
    from storningsverket.config import Settings, SensorConfig
    from storningsverket.db import connect, gnss_events_since
    from storningsverket.receivers.manager import Receivers

    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        c, _ = srv.accept()
        for i in range(30):
            jam = 8 <= i < 18
            try:
                c.sendall(nav_pvt(58.35, 11.92, 45, fix=not jam) + nav_sat([(0, 3, 20 if jam else 44)]) + mon_hw(230 if jam else 10, 3 if jam else 1))
            except OSError:
                return
            time.sleep(0.05)
        time.sleep(0.5)
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    s = Settings()
    s.data_dir = tmp_path
    s.database = tmp_path / "stv.sqlite"
    s.sensors = [SensorConfig(id="g1", name="GNSS", kind="gnss", host="127.0.0.1", port=port, position="egen", lat=58.35, lon=11.92, alt_m=45.0)]
    mgr = Receivers(s)
    mgr.apply()
    try:
        deadline = time.time() + 6
        while time.time() < deadline:
            conn = connect(s.db_path)
            kinds = {e["kind"] for e in gnss_events_since(conn, "2000-01-01T00:00:00Z")}
            conn.close()
            if {"fix_loss", "jamming", "fix_back"} <= kinds:
                break
            time.sleep(0.2)
        assert {"fix_loss", "jamming", "fix_back"} <= kinds, kinds
        st = mgr.inputs["g1"].status()
        assert st["gnss"]["messages"] > 0
        assert mgr.gnss()[0]["sensor_id"] == "g1"
        # LARM + X9 constraint
        from storningsverket.localize.gnss_constraint import constraints_from_fix_loss
        from storningsverket.sensor_stats import gnss_alerts

        conn = connect(s.db_path)
        al = gnss_alerts(conn, s, minutes=60)
        ev = gnss_events_since(conn, "2000-01-01T00:00:00Z", kinds=("fix_loss", "jamming"))
        conn.close()
        assert any(a["kind"] == "gnss_sensor" for a in al), al
        circles = constraints_from_fix_loss(ev)
        assert circles and abs(circles[0]["lat"] - 58.35) < 1e-6 and circles[0]["radius_m"] > 10000
    finally:
        mgr.stop()
        srv.close()


def test_gnss_sensor_validates_and_persists(tmp_path):
    from storningsverket.receivers.manager import validate_sensor
    from storningsverket.settingsconf import sensors_block

    d = validate_sensor({"kind": "ubx", "name": "Tak", "device": "COM3", "baud": 9600})
    assert d["kind"] == "gnss" and d["device"] == "COM3" and d["baud"] == 9600
    y = sensors_block([d])
    assert 'device: "COM3"' in y and "baud: 9600" in y
