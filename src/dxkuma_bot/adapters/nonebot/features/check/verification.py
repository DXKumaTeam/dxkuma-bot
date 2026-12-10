"""Achievement legality + sampling for maimai DX records.

Two public coroutines:

* :func:`check` — given an achievement (and optionally the combo lamp / DX score /
  note counts), decide whether the score is ``LEGAL`` / ``SUSPICIOUS`` / ``ILLEGAL``.
* :func:`random_legal` — sample a reachable achievement within a range together
  with a concrete judgment distribution that produces it.

Scoring model. Each note is judged Critical Perfect / Perfect / Great / Good /
Miss. Achievement (0–101%) is ``Σ c1 / m + Σ c2 / (100 n)`` where ``m`` is the
weighted note total and the break-only ``c2`` pool contributes the final 1%.
Critical Perfect and Perfect score the same achievement but differ in DX score,
so the DX score is what distinguishes them. Misses contribute nothing yet still
count toward the note total — i.e. a note type's judged count may be *less* than
its note count, the deficit being misses.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from enum import IntEnum, StrEnum

import numpy as np
from scipy.signal import fftconvolve

# Achievement weight × 500 per note type: tap, hold, slide, touch, break.
_V1 = (500, 1000, 1500, 500, 2500)

# Every achievement C1 is a multiple of 50 and every break bonus a multiple of 5;
# work in those reduced units to keep the reachability arrays small.
_XU = 50
_YU = 5

# Break C1 values (in _XU units) are all multiples of 5: {0,20,25,30,40,50}.
_XU5 = _XU * 5

# A stored achievement is a 4-decimal percent → one display unit is 1e-6 of the
# fraction. Allow one unit (plus float slack) so the game's rounding still matches.
_TOL = 1.5e-6

# Judgment ranks, worst → best.
_MISS, _GOOD, _GREAT, _PERFECT, _CRIT = 0, 1, 2, 3, 4


class Legality(StrEnum):
    LEGAL = "legal"
    SUSPICIOUS = "suspicious"
    ILLEGAL = "illegal"


class Combo(IntEnum):
    """Combo lamp expressed as the minimum judgment rank every note must reach."""

    NONE = _MISS
    FC = _GOOD
    FCP = _GREAT
    AP = _PERFECT
    APP = _CRIT

    @classmethod
    def from_flag(cls, flag: str | None) -> Combo:
        return {
            "fc": cls.FC,
            "fcp": cls.FCP,
            "ap": cls.AP,
            "app": cls.APP,
        }.get(flag or "", cls.NONE)


def _nonbreak_options(a: int) -> list[tuple[int, int, int]]:
    v = _V1[a]
    return [
        (_CRIT, v, 0),
        (_PERFECT, v, 0),
        (_GREAT, v * 4 // 5, 0),
        (_GOOD, v // 2, 0),
        (_MISS, 0, 0),
    ]


_BREAK_OPTIONS: list[tuple[int, int, int]] = [
    (_CRIT, 2500, 100),
    (_PERFECT, 2500, 75),
    (_PERFECT, 2500, 50),
    (_GREAT, 2000, 40),
    (_GREAT, 1500, 40),
    (_GREAT, 1250, 40),
    (_GOOD, 1000, 30),
    (_MISS, 0, 0),
]


def _to_K(notes: Sequence[int]) -> list[int]:
    values = list(notes)
    if len(values) < 5:
        values.insert(3, 0)
    return [int(x) for x in values]


def _reach_nonbreak(
    k_nb: tuple[int, int, int, int], min_rank: int
) -> np.ndarray:
    arr: np.ndarray | None = None
    for a in range(4):
        k = k_nb[a]
        vals = sorted(
            {c1 for (r, c1, _) in _nonbreak_options(a) if r >= min_rank}
        )
        if k == 0:
            part = np.array([True])
        else:
            vmin = vals[0]
            base = vmin * k // _XU
            span = vals[-1] * k // _XU
            picks = np.full(span - base + 1, k + 1, np.int32)
            picks[0] = 0
            for d in sorted({(v - vmin) // _XU for v in vals if v > vmin}):
                for r in range(min(d, len(picks))):
                    s = picks[r::d]
                    if len(s) <= 1:
                        continue
                    idx = np.arange(len(s) - 1, dtype=np.int32)
                    t = s[:-1] - idx
                    np.minimum(
                        s[1:], np.minimum.accumulate(t) + idx + 1, out=s[1:]
                    )
            part = np.zeros(span + 1, bool)
            part[base:] = picks <= k
        arr = (
            part
            if arr is None
            else np.convolve(arr.astype(np.int32), part.astype(np.int32)) > 0
        )
    return arr if arr is not None else np.array([True])


def _conv2(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return fftconvolve(a.astype(np.float32), b.astype(np.float32)) > 0.5


def _reach_breaks(k4: int, min_rank: int) -> np.ndarray:
    if k4 == 0:
        out = np.zeros((1, 1), bool)
        out[0, 0] = True
    else:
        opts = [
            (c1 // _XU5, c2 // _YU)
            for (r, c1, c2) in _BREAK_OPTIONS
            if r >= min_rank
        ]
        base = np.zeros(
            (max(x for x, _ in opts) + 1, max(y for _, y in opts) + 1), bool
        )
        for x, y in opts:
            base[x, y] = True
        result: np.ndarray | None = None
        power = base
        while k4:
            if k4 & 1:
                result = (
                    power.copy() if result is None else _conv2(result, power)
                )
            k4 >>= 1
            if k4:
                power = _conv2(power, power)
        assert result is not None
        out = result
    return out


def _achievement_feasible(frac: float, K: list[int], min_rank: int) -> bool:
    m = sum(_V1[a] * K[a] for a in range(5))
    n = 100 * K[4]
    if m == 0 or n == 0:
        return False
    xnb = _reach_nonbreak((K[0], K[1], K[2], K[3]), min_rank)
    length = len(xnb)
    xs5, ys = np.nonzero(_reach_breaks(K[4], min_rank))
    xs = xs5 * 5
    req = (frac - ys * _YU / (100.0 * n)) * m / _XU - xs
    for cand in (np.floor(req).astype(np.int64), np.ceil(req).astype(np.int64)):
        valid = (cand >= 0) & (cand < length)
        safe = np.where(valid, cand, 0)
        hit = valid & xnb[safe]
        got = _XU * (safe + xs) / m + ys * _YU / (100.0 * n)
        if np.any(hit & (np.abs(got - frac) <= _TOL)):
            return True
    return False


_BIG = 1 << 30


def _dx_of(rank: int) -> int:
    return max(0, rank - 1)


_BIG_S = 16000


def _nonbreak_dx_bounds(
    k_nb: tuple[int, int, int, int], min_rank: int
) -> tuple[np.ndarray, np.ndarray]:
    maxx = sum(_V1[a] // _XU * k_nb[a] for a in range(4))
    buf = [
        np.full(maxx + 1, _BIG_S, np.int16),
        np.full(maxx + 1, _BIG_S, np.int16),
    ]
    buf_max = [
        np.full(maxx + 1, -_BIG_S, np.int16),
        np.full(maxx + 1, -_BIG_S, np.int16),
    ]
    buf[0][0] = buf_max[0][0] = 0
    cur = 0
    for a in range(4):
        opts = [
            (c1 // _XU, _dx_of(r))
            for (r, c1, _) in _nonbreak_options(a)
            if r >= min_rank
        ]
        nxt = 1 - cur
        for _ in range(k_nb[a]):
            buf[nxt][:] = _BIG_S
            buf_max[nxt][:] = -_BIG_S
            for c1, dx in opts:
                if c1 == 0:
                    np.minimum(buf[nxt], buf[cur] + dx, out=buf[nxt])
                    np.maximum(
                        buf_max[nxt], buf_max[cur] + dx, out=buf_max[nxt]
                    )
                else:
                    np.minimum(
                        buf[nxt][c1:], buf[cur][:-c1] + dx, out=buf[nxt][c1:]
                    )
                    np.maximum(
                        buf_max[nxt][c1:],
                        buf_max[cur][:-c1] + dx,
                        out=buf_max[nxt][c1:],
                    )
            cur, nxt = nxt, cur
    dmin = buf[cur].astype(np.int32)
    dmin[dmin == _BIG_S] = _BIG
    dmax = buf_max[cur].astype(np.int32)
    return dmin, dmax


def _break_dx_bounds(k4: int, min_rank: int) -> tuple[np.ndarray, np.ndarray]:
    opts = [
        (c2 // _YU, _dx_of(r))
        for (r, _, c2) in _BREAK_OPTIONS
        if r >= min_rank
    ]
    maxy = max(c2 for c2, _ in opts) * k4
    buf = [
        np.full(maxy + 1, _BIG, np.int32),
        np.full(maxy + 1, _BIG, np.int32),
    ]
    buf_max = [
        np.full(maxy + 1, -_BIG, np.int32),
        np.full(maxy + 1, -_BIG, np.int32),
    ]
    buf[0][0] = buf_max[0][0] = 0
    cur = 0
    for _ in range(k4):
        nxt = 1 - cur
        buf[nxt][:] = _BIG
        buf_max[nxt][:] = -_BIG
        for c2, dx in opts:
            if c2 == 0:
                np.minimum(buf[nxt], buf[cur] + dx, out=buf[nxt])
                np.maximum(buf_max[nxt], buf_max[cur] + dx, out=buf_max[nxt])
            else:
                np.minimum(
                    buf[nxt][c2:], buf[cur][:-c2] + dx, out=buf[nxt][c2:]
                )
                np.maximum(
                    buf_max[nxt][c2:],
                    buf_max[cur][:-c2] + dx,
                    out=buf_max[nxt][c2:],
                )
        cur, nxt = nxt, cur
    return buf[cur], buf_max[cur]


def _dx_interval(
    frac: float, K: list[int], min_rank: int
) -> tuple[int, int] | None:
    m = sum(_V1[a] * K[a] for a in range(5))
    n = 100 * K[4]
    if m == 0 or n == 0:
        return None
    nb_min, nb_max = _nonbreak_dx_bounds((K[0], K[1], K[2], K[3]), min_rank)
    length = len(nb_min)
    br_min, br_max = _break_dx_bounds(K[4], min_rank)
    xs5, ys = np.nonzero(_reach_breaks(K[4], min_rank))
    xs = xs5 * 5
    req = (frac - ys * _YU / (100.0 * n)) * m / _XU - xs
    lo = hi = None
    for cand in (np.floor(req).astype(np.int64), np.ceil(req).astype(np.int64)):
        valid = (cand >= 0) & (cand < length)
        safe = np.where(valid, cand, 0)
        got = _XU * (safe + xs) / m + ys * _YU / (100.0 * n)
        feasible = (
            valid
            & (nb_min[safe] < _BIG)
            & (np.abs(got - frac) <= _TOL)
        )
        if not np.any(feasible):
            continue
        cand_lo = (nb_min[safe] + br_min[ys])[feasible]
        cand_hi = (nb_max[safe] + br_max[ys])[feasible]
        lo = cand_lo.min() if lo is None else min(lo, cand_lo.min())
        hi = cand_hi.max() if hi is None else max(hi, cand_hi.max())
    if lo is None or hi is None:
        return None
    return int(lo), int(hi)


def _check(
    achievement: float,
    notes: Sequence[int],
    combo: Combo | None = None,
    dx_score: int | None = None,
) -> Legality:
    K = _to_K(notes)
    frac = achievement / 100.0
    n_total = sum(K)

    eff = combo if combo is not None and combo != Combo.NONE else None

    if achievement == 0.0:
        if eff is not None:
            return Legality.ILLEGAL
        if dx_score is not None and dx_score != 0:
            return Legality.ILLEGAL
        return Legality.LEGAL

    if eff is not None and eff >= Combo.AP and frac < 1.005:
        return Legality.ILLEGAL

    if (
        eff is not None
        and eff >= Combo.FCP
        and dx_score is not None
        and dx_score < n_total
    ):
        return Legality.ILLEGAL

    if (
        eff is not None
        and eff >= Combo.AP
        and dx_score is not None
        and dx_score < 2 * n_total
    ):
        return Legality.ILLEGAL

    if achievement == 101.0:
        if dx_score is not None and dx_score < 2 * n_total + K[4]:
            return Legality.ILLEGAL
        if eff is not None and eff < Combo.AP:
            return Legality.ILLEGAL

    if not (achievement == 101.0 and K[4] > 0) and not _achievement_feasible(
        frac, K, _MISS
    ):
        return Legality.ILLEGAL

    if dx_score is None:
        return Legality.LEGAL

    if dx_score > 3 * n_total:
        return Legality.ILLEGAL

    lo_interval = _dx_interval(frac, K, _MISS)
    if lo_interval is not None and dx_score < lo_interval[0]:
        return Legality.ILLEGAL

    return Legality.LEGAL


async def check(
    achievement: float,
    notes: Sequence[int],
    combo: Combo | None = None,
    dx_score: int | None = None,
) -> Legality:
    return await asyncio.to_thread(_check, achievement, notes, combo, dx_score)


_TYPE_NAMES = ("tap", "hold", "slide", "touch", "break")
_RANK_NAMES = ("miss", "good", "great", "perfect", "cp")


def _random_legal(
    notes: Sequence[int], low: float, high: float, seed: int
) -> tuple[float, dict[str, dict[str, int]]] | None:
    K = _to_K(notes)
    m = sum(_V1[a] * K[a] for a in range(5))
    n = 100 * K[4]
    if m == 0 or n == 0:
        return None
    lo_f = max(0.0, low / 100.0)
    hi_f = min(1.01, high / 100.0)
    if lo_f > hi_f:
        return None

    opts = [_BREAK_OPTIONS if a == 4 else _nonbreak_options(a) for a in range(5)]
    ranks = [np.array([r for (r, _, _) in opts[a]]) for a in range(5)]
    c1s = [np.array([c1 for (_, c1, _) in opts[a]]) for a in range(5)]
    c2s = [np.array([c2 for (_, _, c2) in opts[a]]) for a in range(5)]

    rng = np.random.default_rng(seed)
    target = (lo_f + hi_f) / 2
    for _ in range(256):
        skill = float(np.clip(rng.normal(target, 0.12), 0.0, 1.0))
        counts: list[np.ndarray] = []
        x = y = 0
        for a in range(5):
            if K[a] == 0:
                counts.append(np.zeros(len(opts[a]), int))
                continue
            w = np.exp(-((ranks[a] - skill * 4) ** 2) / (2 * 0.7**2))
            idx = rng.choice(len(opts[a]), size=K[a], p=w / w.sum())
            cnt = np.bincount(idx, minlength=len(opts[a]))
            counts.append(cnt)
            x += int((cnt * c1s[a]).sum())
            y += int((cnt * c2s[a]).sum())
        ach = x / m + y / (100.0 * n)
        if lo_f - _TOL <= ach <= hi_f + _TOL:
            dist = {
                _TYPE_NAMES[a]: {
                    _RANK_NAMES[r]: int(counts[a][ranks[a] == r].sum())
                    for r in range(5)
                }
                for a in range(5)
            }
            return round(ach * 100.0, 4), dist
    return None


async def random_legal(
    notes: Sequence[int], low: float, high: float, seed: int
) -> tuple[float, dict[str, dict[str, int]]] | None:
    return await asyncio.to_thread(_random_legal, notes, low, high, seed)
