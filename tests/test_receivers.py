"""Own receivers: Mode S decoding, BEAST/SBS/NMEA parsing over mocked sockets, merge/dedupe."""

from __future__ import annotations

import socket
import threading
import time

import pytest

from storningsverket.adsb.ingest import merge_local, process_payload
from storningsverket.config import Settings
from storningsverket.receivers.manager import ReceiverError, Receivers, probe_input, validate_input
from storningsverket.receivers.modes import Tracker, cpr_local, crc_ok
from storningsverket.receivers.streams import BeastParser, SbsTracker

IDENT = "8D4840D6202CC371C32CE0576098"
POS_EVEN = "8D40621D58C382D690C8AC2863A7"
POS_ODD = "8D40621D58C386435CC412692AD6"
VEL = "8D485020994409940838175B284F"


def beast_frame(hexmsg: str) -> bytes:
    body = bytes(6) + b"\x40" + bytes.fromhex(hexmsg)
    return b"\x1a3" + body.replace(b"\x1a", b"\x1a\x1a")


def test_modes_reference_messages() -> None:
    assert crc_ok(bytes.fromhex(IDENT))
    bad = bytearray.fromhex(IDENT)
    bad[5] ^= 0x10
    assert not crc_ok(bytes(bad))
    t = Tracker()
    t.feed(bytes.fromhex(IDENT), 0)
    t.feed(bytes.fromhex(POS_EVEN), 1)
    t.feed(bytes.fromhex(POS_ODD), 2)
    t.feed(bytes.fromhex(VEL), 3)
    assert t.ac["4840d6"]["flight"] == "KLM1023"
    a = t.ac["40621d"]
    assert abs(a["lat"] - 52.26578) < 1e-4 and abs(a["lon"] - 3.93891) < 1e-4
    assert a["alt_baro"] == 38000 and a["nic"] == 8
    v = t.ac["485020"]
    assert round(v["gs"]) == 159 and abs(v["track"] - 182.88) < 0.1 and v["baro_rate"] == -832
    assert t.n_bad_crc == 0
    t.feed(bytes(bad), 4)
    assert t.n_bad_crc == 1
    lat, lon = cpr_local((93000, 51372), False, 52.258, 3.918)
    assert abs(lat - 52.2572) < 1e-3 and abs(lon - 3.9194) < 1e-3


def test_far_position_relative_to_receiver_is_rejected() -> None:
    t = Tracker(ref=(57.7, 12.4), max_range_km=500)  # the reference pair is over the Netherlands, ~800 km away
    t.feed(bytes.fromhex(POS_EVEN), 1)
    t.feed(bytes.fromhex(POS_ODD), 2)
    assert t.ac["40621d"].get("lat") is None


def test_beast_parser_handles_split_and_escaped_frames() -> None:
    p = BeastParser()
    stream = beast_frame(IDENT) + b"\x1a2" + bytes(7) + bytes(7) + beast_frame(VEL)
    stream = b"garbage" + stream
    msgs = []
    for i in range(0, len(stream), 5):  # trickle in 5-byte chunks
        msgs += p.feed(stream[i : i + 5])
    longs = [m for m in msgs if len(m) == 14]
    assert [m.hex().upper() for m in longs] == [IDENT, VEL]
    # a 0x1a inside the payload must be un-escaped
    raw = bytes.fromhex("8D1A1A1A00000000000000000000")
    assert BeastParser().feed(b"\x1a3" + (bytes(6) + b"\x10" + raw).replace(b"\x1a", b"\x1a\x1a")) == [raw]


def test_sbs_tracker_without_integrity() -> None:
    s = SbsTracker()
    assert s.feed_line("MSG,1,1,1,4AC9E5,1,2026/11/30,18:00:00.000,2026/11/30,18:00:00.000,SAS123,,,,,,,,,,,0", 0)
    assert s.feed_line("MSG,3,1,1,4AC9E5,1,2026/11/30,18:00:01.000,2026/11/30,18:00:01.000,,36000,,,57.71,12.45,,,0,0,0,0", 1)
    assert s.feed_line("MSG,4,1,1,4AC9E5,1,2026/11/30,18:00:02.000,2026/11/30,18:00:02.000,,,450,92,,,-64,,0,0,0,0", 2)
    assert not s.feed_line("not,a,message", 2)
    (a,) = s.snapshot(now=3)
    assert a["flight"] == "SAS123" and a["alt_baro"] == 36000 and a["gs"] == 450 and a["lat"] == 57.71
    assert "nic" not in a


def test_validate_input() -> None:
    assert validate_input("adsb", {"kind": "beast"})["port"] == 30005
    assert validate_input("ais", {"kind": "udp", "host": "0.0.0.0"})["port"] == 10110
    assert validate_input("adsb", {"kind": "json"})["url"].endswith("aircraft.json")
    for bad in ({"kind": "x"}, {"kind": "beast", "port": 70000}, {"kind": "sbs", "host": "a b"}, {"kind": "tcp", "port": "abc"}):
        with pytest.raises(ReceiverError):
            validate_input("ais" if bad["kind"] == "tcp" else "adsb", bad)


class _Server:
    """Tiny TCP server that sends a byte string to each client, then idles."""

    def __init__(self, payload: bytes, repeat: int = 1):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.payload, self.repeat = payload, repeat
        self.stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        self.sock.settimeout(0.2)
        while not self.stop.is_set():
            try:
                c, _ = self.sock.accept()
            except OSError:
                continue
            try:
                for _ in range(self.repeat):
                    c.sendall(self.payload)
                    time.sleep(0.05)
                self.stop.wait(1.5)
            finally:
                c.close()

    def close(self) -> None:
        self.stop.set()
        self.sock.close()


def test_beast_input_over_tcp_and_connection_test() -> None:
    srv = _Server(beast_frame(IDENT) + beast_frame(POS_EVEN) + beast_frame(POS_ODD) + beast_frame(VEL))
    try:
        cfg = validate_input("adsb", {"kind": "beast", "host": "127.0.0.1", "port": srv.port})
        res = probe_input("adsb", cfg, seconds=1.0)
        assert res["ok"] and res["messages"] == 4 and res["targets"] == 1, res
    finally:
        srv.close()


def test_connection_test_reports_refused_port_in_swedish() -> None:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    res = probe_input("adsb", validate_input("adsb", {"kind": "sbs", "port": port}), seconds=1.0)
    assert not res["ok"] and "nekad" in res["detail"]


def test_nmea_tcp_and_udp_inputs_feed_vessels() -> None:
    lines = (
        "!AIVDM,1,1,,A,15MgK45P3@G?fl0E`JbR0OwT0@MS,0*4E\r\n"
        "!AIVDM,1,1,,A,13u?etPv2;0n:dDPwUM1U1Cb069D,0*24\r\n"
    ).encode()
    srv = _Server(lines)
    try:
        res = probe_input("ais", validate_input("ais", {"kind": "tcp", "port": srv.port}), seconds=1.0)
        assert res["ok"] and res["targets"] == 2, res
    finally:
        srv.close()
    # UDP: running reader in a Receivers manager
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    uport = probe.getsockname()[1]
    probe.close()
    from storningsverket.config import SensorConfig

    st = Settings()
    st.sensors = [SensorConfig(id="ais1", name="Taket AIS", kind="nmea-udp", port=uport)]
    mgr = Receivers(st)
    mgr.apply()
    try:
        time.sleep(0.3)
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.sendto(lines, ("127.0.0.1", uport))
        tx.close()
        for _ in range(30):
            if len(mgr.vessels()) == 2:
                break
            time.sleep(0.1)
        vs = mgr.vessels()
        assert len(vs) == 2 and all(v["source"] == "egen:nmea-udp@ais1" for v in vs)
        st_ = mgr.status()
        assert st_["n_receiving"] == 1 and st_["sensors"][0]["receiving"] and st_["sensors"][0]["name"] == "Taket AIS"
    finally:
        mgr.stop()


def test_merge_local_dedupes_by_hex_and_marks_source() -> None:
    net = {"now": 1, "ac": [
        {"hex": "4ac9e5", "lat": 57.0, "lon": 12.0, "t": "A320", "r": "SE-ROM", "nic": 8, "nac_p": 9},
        {"hex": "abcdef", "lat": 58.0, "lon": 13.0, "nic": 8},
    ]}
    local = [{"hex": "4AC9E5", "lat": 57.71, "lon": 12.45, "type": "sbs", "_src": "egen:sbs"},
             {"hex": "111111", "lat": 57.5, "lon": 12.1, "nic": 7, "_src": "egen:beast"}]
    out = merge_local(net, local)
    by = {a["hex"].lower(): a for a in out["ac"]}
    assert len(by) == 3
    m = by["4ac9e5"]
    assert m["lat"] == 57.71 and m["t"] == "A320" and m["r"] == "SE-ROM" and "nic" not in m  # SBS: no integrity mixed in
    res = process_payload(out, Settings(), "adsb.fi")
    src = {r["icao"]: r["source"] for r in res["observations"]}
    # seen by the network too: own sensor stays first, the network is named after it
    assert src["4ac9e5"] == "egen:sbs+nät" and src["111111"] == "egen:beast" and src["abcdef"] == "adsb.fi"
    alone = merge_local(None, local)
    assert len(alone["ac"]) == 2
