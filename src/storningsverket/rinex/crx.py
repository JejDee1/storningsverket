"""Compact RINEX 3 (Hatanaka) -> RINEX 3 observation text, pure Python.

Follows the CRINEX 3 rules used by RNX2CRX/CRX2RNX (Y. Hatanaka): the epoch line
and the LLI/SSI flags are text-differenced against the previous one (space =
unchanged, '&' = blank, other = new character); each observable is an integer
(units of 0.001) sent either as ``N&value`` (start of an arc with difference
order N) or as the N-th order difference to recover.
"""

from __future__ import annotations

import gzip
from typing import Iterable


def _repair(old: str, diff: str) -> str:
    out = list(old)
    for i, c in enumerate(diff):
        if i >= len(out):
            out.append(" " if c in " &" else c)
            continue
        if c == " ":
            continue
        out[i] = " " if c == "&" else c
    return "".join(out)


class _Arc:
    __slots__ = ("order", "k", "u")

    def __init__(self, order: int, value: int):
        self.order = order
        self.k = 0
        self.u = [value] + [0] * order

    def push(self, diff: int) -> int:
        if self.k < self.order:
            self.k += 1
        self.u[self.k] = diff
        for j in range(self.k, 0, -1):
            self.u[j - 1] += self.u[j]
        return self.u[0]


def _fmt_value(v: int | None, lli: str, ssi: str) -> str:
    if v is None:
        return " " * 16
    s = f"{v / 1000.0:14.3f}"
    if len(s) > 14:
        s = s[-14:]
    return s + (lli if lli not in ("&",) else " ") + (ssi if ssi not in ("&",) else " ")


def crx_to_rnx_lines(lines: Iterable[str]) -> Iterable[str]:
    it = iter(lines)
    first = next(it, "")
    if "CRINEX" not in first:
        raise ValueError("inte Compact RINEX")
    if not first.startswith("3."):
        raise ValueError("endast CRINEX 3 stöds")
    next(it, "")  # CRINEX PROG / DATE
    types: dict[str, int] = {}
    pending_sys = ""
    for ln in it:
        yield ln
        lab = ln[60:].strip()
        if lab == "SYS / # / OBS TYPES":
            if ln[0] != " ":
                pending_sys = ln[0]
                types[pending_sys] = int(ln[1:6])
        if lab == "END OF HEADER":
            break
    epoch = ""
    arcs: dict[tuple[str, int], _Arc] = {}
    flags: dict[str, str] = {}
    for ln in it:
        ln = ln.rstrip("\n").rstrip("\r")
        if ln.startswith(">"):
            epoch = ln  # re-initialisation of the epoch line
            arcs = {k: v for k, v in arcs.items()}
        elif ln.startswith("&"):
            epoch = _repair(epoch, ln)
        else:
            epoch = _repair(epoch, ln)
        if not epoch.startswith(">"):
            continue
        clock = next(it, "")
        try:
            nsat = int(epoch[32:35])
            evflag = int(epoch[31:32] or 0)
        except ValueError:
            nsat, evflag = 0, 0
        sats = [epoch[41 + 3 * i: 44 + 3 * i] for i in range(nsat)]
        if evflag > 1:  # special event: following lines are header-like records
            yield epoch[:41].rstrip()
            for _ in range(nsat):
                yield next(it, "").rstrip("\n")
            continue
        clk = clock.strip()
        yield epoch[:35] + ("" if not clk else "      " + clk)
        for sv in sats:
            data = next(it, "").rstrip("\n").rstrip("\r")
            n = types.get(sv[0], 0)
            parts = data.split(" ", n)
            vals = parts[:n] + [""] * (n - len(parts[:n]))
            fl_diff = parts[n] if len(parts) > n else ""
            fl = _repair(flags.get(sv, ""), fl_diff)
            flags[sv] = fl
            out = [sv]
            for j in range(n):
                f = vals[j]
                key = (sv, j)
                v: int | None
                if not f:
                    arcs.pop(key, None)
                    v = None
                elif "&" in f:
                    o, x = f.split("&", 1)
                    arc = _Arc(int(o or 0), int(x))
                    arcs[key] = arc
                    v = arc.u[0]
                else:
                    arc = arcs.get(key)
                    if arc is None:
                        v = None
                    else:
                        v = arc.push(int(f))
                lli = fl[2 * j] if 2 * j < len(fl) else " "
                ssi = fl[2 * j + 1] if 2 * j + 1 < len(fl) else " "
                out.append(_fmt_value(v, lli, ssi))
            yield "".join(out).rstrip()


def crx_to_rnx(text: str) -> str:
    return "\n".join(crx_to_rnx_lines(text.splitlines())) + "\n"


def read_crx_gz(data: bytes) -> str:
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    return crx_to_rnx(raw.decode("ascii", "replace"))
