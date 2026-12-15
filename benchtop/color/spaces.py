"""Camera log curves, gamuts, working spaces and a preview display transform.

Every curve is the manufacturer's published formula. `tests/test_color.py` checks each one against
the colour-science reference implementation when that package is installed.

Signals are floats in 0..1 as Resolve shows them (video levels already scaled to full range).
"""
from __future__ import annotations

from typing import Callable, Dict, Tuple

import numpy as np

Array = np.ndarray


# ---------------------------------------------------------------------------- log curves
def _slog3(x: Array) -> Array:
    cv = x * 1023.0
    return np.where(cv >= 171.2102946929, (10.0 ** ((cv - 420.0) / 261.5)) * (0.18 + 0.01) - 0.01,
                    (cv - 95.0) * 0.01125 / (171.2102946929 - 95.0))


def _slog3_enc(y: Array) -> Array:
    cv = np.where(y >= 0.01125, 420.0 + np.log10((np.maximum(y, 1e-10) + 0.01) / (0.18 + 0.01)) * 261.5,
                  y * (171.2102946929 - 95.0) / 0.01125 + 95.0)
    return cv / 1023.0


_L3 = dict(cut=0.010591, a=5.555556, b=0.052272, c=0.247190, d=0.385537, e=5.367655, f=0.092809)


def _logc3(t: Array) -> Array:
    k = _L3
    return np.where(t > k["e"] * k["cut"] + k["f"], (10.0 ** ((t - k["d"]) / k["c"]) - k["b"]) / k["a"], (t - k["f"]) / k["e"])


def _logc3_enc(x: Array) -> Array:
    k = _L3
    return np.where(x > k["cut"], k["c"] * np.log10(np.maximum(k["a"] * x + k["b"], 1e-10)) + k["d"], k["e"] * x + k["f"])


_C4A = (2.0 ** 18 - 16) / 117.45
_C4B = (1023.0 - 95.0) / 1023.0
_C4C = 95.0 / 1023.0
_C4S = (7 * np.log(2) * 2 ** (7 - 14 * _C4C / _C4B)) / (_C4A * _C4B)
_C4T = (2 ** (14 * (-_C4C / _C4B) + 6) - 64) / _C4A


def _logc4(e: Array) -> Array:
    return np.where(e >= 0, (2.0 ** (14 * (e - _C4C) / _C4B + 6) - 64) / _C4A, e * _C4S + _C4T)


def _logc4_enc(x: Array) -> Array:
    return np.where(x >= _C4T, (np.log2(np.maximum(_C4A * x + 64, 1e-10)) - 6) / 14 * _C4B + _C4C, (x - _C4T) / _C4S)


def _vlog(x: Array) -> Array:
    b, c, d = 0.00873, 0.241514, 0.598206
    return np.where(x < 0.181, (x - 0.125) / 5.6, 10.0 ** ((x - d) / c) - b)


def _vlog_enc(y: Array) -> Array:
    b, c, d = 0.00873, 0.241514, 0.598206
    return np.where(y < 0.01, 5.6 * y + 0.125, c * np.log10(np.maximum(y + b, 1e-10)) + d)


def _clog3(x: Array) -> Array:
    """Canon Log 3, v1.2 constants (Canon, 2020)."""
    out = np.where(x < 0.097465473, -(10.0 ** ((0.12783901 - x) / 0.36726845) - 1) / 14.98325,
                   np.where(x <= 0.15277891, (x - 0.12512219) / 1.9754798,
                            (10.0 ** ((x - 0.12240537) / 0.36726845) - 1) / 14.98325))
    return out * 0.9  # Canon's curve is written in reflectance units


def _clog3_enc(y: Array) -> Array:
    y = y / 0.9
    return np.where(y < -0.014, -0.36726845 * np.log10(np.maximum(-y * 14.98325 + 1, 1e-10)) + 0.12783901,
                    np.where(y <= 0.014, 1.9754798 * y + 0.12512219,
                             0.36726845 * np.log10(np.maximum(y * 14.98325 + 1, 1e-10)) + 0.12240537))


_BM = dict(A=0.08692876065491224, B=0.005494072432257808, C=0.5300133392291939, D=8.283605932402494,
           E=0.09246575342465753, cut=0.005)


def _bmdgen5(y: Array) -> Array:
    k = _BM
    return np.where(y < k["D"] * k["cut"] + k["E"], (y - k["E"]) / k["D"], np.exp((y - k["C"]) / k["A"]) - k["B"])


def _bmdgen5_enc(x: Array) -> Array:
    k = _BM
    return np.where(x < k["cut"], k["D"] * x + k["E"], k["A"] * np.log(np.maximum(x + k["B"], 1e-10)) + k["C"])


def _log3g10(y: Array) -> Array:
    a, b, c, g = 0.224282, 155.975327, 0.01, 15.1927
    return np.where(y < 0, y / g - c, (10.0 ** (y / a) - 1) / b - c)


def _log3g10_enc(x: Array) -> Array:
    a, b, c, g = 0.224282, 155.975327, 0.01, 15.1927
    x = x + c
    return np.where(x < 0, x * g, a * np.log10(np.maximum(x * b + 1, 1e-10)))


_AL = dict(R0=-0.05641088, Rt=0.01, c=47.28711236, b=0.00964052, g=0.08550479, beta=0.69336945)


def _applelog(p: Array) -> Array:
    k = _AL
    pt = k["c"] * (k["Rt"] - k["R0"]) ** 2
    return np.where(p >= pt, 2.0 ** ((p - k["beta"]) / k["g"]) - k["b"],
                    np.where(p >= 0, np.sqrt(np.maximum(p, 0) / k["c"]) + k["R0"], k["R0"]))


def _applelog_enc(r: Array) -> Array:
    k = _AL
    return np.where(r >= k["Rt"], k["g"] * np.log2(np.maximum(r + k["b"], 1e-10)) + k["beta"],
                    np.where(r >= k["R0"], k["c"] * (r - k["R0"]) ** 2, 0.0))


_SAMSUNG = dict(xt=0.01, x0=-0.05, yt=0.206561909, a1=0.258984868, b1=0.0003645, g1=0.720504856,
                a2=-0.20942, b2=0.016904, g2=-0.24597)


def _samsunglog(x: Array) -> Array:
    """Samsung Log decode from the 2025 Samsung Log white paper."""
    k = _SAMSUNG
    return np.where(x >= k["yt"], 10.0 ** ((x - k["g1"]) / k["a1"]) - k["b1"],
                    np.where(x >= 0, k["b2"] - 10.0 ** ((x - k["g2"]) / k["a2"]), k["x0"]))


def _samsunglog_enc(x: Array) -> Array:
    k = _SAMSUNG
    return np.where(x >= k["xt"], k["a1"] * np.log10(np.maximum(x + k["b1"], 1e-10)) + k["g1"],
                    np.where(x >= k["x0"], k["a2"] * np.log10(np.maximum(k["b2"] - x, 1e-10)) + k["g2"], 0.0))


def _dlog(x: Array) -> Array:
    return np.where(x <= 0.14, (x - 0.0929) / 6.025, (10.0 ** (3.89616 * x - 2.27752) - 0.0108) / 0.9892)


def _dlog_enc(y: Array) -> Array:
    return np.where(y <= 0.0078, 6.025 * y + 0.0929, (np.log10(np.maximum(y * 0.9892 + 0.0108, 1e-10)) * 0.256663) + 0.584555)


_FL2 = dict(a=5.555556, b=0.064829, c=0.245281, d=0.384316, e=8.799461, f=0.092864, cut1=0.000889, cut2=0.100686685370811)


def _flog2(x: Array) -> Array:
    k = _FL2
    return np.where(x < k["cut2"], (x - k["f"]) / k["e"], (10.0 ** ((x - k["d"]) / k["c"])) / k["a"] - k["b"] / k["a"])


def _flog2_enc(y: Array) -> Array:
    k = _FL2
    return np.where(y < k["cut1"], k["e"] * y + k["f"], k["c"] * np.log10(np.maximum(k["a"] * y + k["b"], 1e-10)) + k["d"])


def _nlog(y: Array) -> Array:
    cut2 = 452.0 / 1023.0
    return np.where(y < cut2, (y / (650.0 / 1023.0)) ** 3 - 0.0075, np.exp((y - 619.0 / 1023.0) / (150.0 / 1023.0)))


def _nlog_enc(x: Array) -> Array:
    return np.where(x < 0.328, (650.0 / 1023.0) * np.cbrt(x + 0.0075), (150.0 / 1023.0) * np.log(np.maximum(x, 1e-10)) + 619.0 / 1023.0)


# Rec.709 video sources are display-referred: decode them through the exact inverse of the preview
# display transform below, so a Rec.709 clip that gets no correction comes back unchanged.
_TM = (2.51, 0.03, 2.43, 0.59, 0.14)
_EXPOSE = 0.6


def _tone(x: Array) -> Array:
    a, b, c, d, e = _TM
    return (x * (a * x + b)) / (x * (c * x + d) + e)


def _tone_inv(t: Array) -> Array:
    a, b, c, d, e = _TM
    t = np.clip(t, 0, 0.9995)
    qa, qb, qc = c * t - a, d * t - b, e * t
    disc = np.sqrt(np.maximum(qb * qb - 4 * qa * qc, 0))
    return (-qb - disc) / (2 * qa)


def _rec709(v: Array) -> Array:
    return _tone_inv(np.clip(v, 0, 1) ** 2.4) / _EXPOSE


def _rec709_enc(y: Array) -> Array:
    return np.clip(_tone(np.clip(y, 0, None) * _EXPOSE), 0, 1) ** (1 / 2.4)


def _linear(x: Array) -> Array:
    return x


# DaVinci Intermediate and ACEScct: the two working spaces Auto Color grades in
_DI = dict(A=0.0075, B=7.0, C=0.07329248, M=10.44426855, lin_cut=0.00262409, log_cut=0.02740668)


def di_encode(x: Array) -> Array:
    k = _DI
    return np.where(x <= k["lin_cut"], x * k["M"], (np.log2(np.maximum(x + k["A"], 1e-10)) + k["B"]) * k["C"])


def di_decode(y: Array) -> Array:
    k = _DI
    return np.where(y <= k["log_cut"], y / k["M"], 2.0 ** (y / k["C"] - k["B"]) - k["A"])


def acescct_encode(x: Array) -> Array:
    return np.where(x <= 0.0078125, 10.5402377416545 * x + 0.0729055341958355, (np.log2(np.maximum(x, 1e-10)) + 9.72) / 17.52)


def acescct_decode(y: Array) -> Array:
    return np.where(y <= 0.155251141552511, (y - 0.0729055341958355) / 10.5402377416545, 2.0 ** (y * 17.52 - 9.72))


CURVES: Dict[str, Tuple[Callable[[Array], Array], Callable[[Array], Array]]] = {
    "slog3": (_slog3, _slog3_enc),
    "logc3": (_logc3, _logc3_enc),
    "logc4": (_logc4, _logc4_enc),
    "vlog": (_vlog, _vlog_enc),
    "clog3": (_clog3, _clog3_enc),
    "bmdfilm5": (_bmdgen5, _bmdgen5_enc),
    "log3g10": (_log3g10, _log3g10_enc),
    "applelog": (_applelog, _applelog_enc),
    "samsunglog": (_samsunglog, _samsunglog_enc),
    "dlog": (_dlog, _dlog_enc),
    "flog2": (_flog2, _flog2_enc),
    "nlog": (_nlog, _nlog_enc),
    "rec709": (_rec709, _rec709_enc),
    "linear": (_linear, _linear),
    "davinci_intermediate": (di_decode, di_encode),
    "acescct": (acescct_decode, acescct_encode),
}

# ---------------------------------------------------------------------------- gamuts
D65 = (0.3127, 0.3290)
ACES_WHITE = (0.32168, 0.33767)

GAMUTS: Dict[str, Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]]] = {
    # name: (R, G, B, white) chromaticities
    "rec709": ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06), D65),
    "rec2020": ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046), D65),
    "sgamut3": ((0.730, 0.280), (0.140, 0.855), (0.100, -0.050), D65),
    "sgamut3cine": ((0.766, 0.275), (0.225, 0.800), (0.089, -0.087), D65),
    "awg3": ((0.6840, 0.3130), (0.2210, 0.8480), (0.0861, -0.1020), D65),
    "awg4": ((0.7347, 0.2653), (0.1424, 0.8576), (0.0991, -0.0308), D65),
    "vgamut": ((0.730, 0.280), (0.165, 0.840), (0.100, -0.030), D65),
    "cinemagamut": ((0.740, 0.270), (0.170, 1.140), (0.080, -0.100), D65),
    "bmdwg5": ((0.7177215, 0.3171181), (0.2280410, 0.8615690), (0.1005841, -0.0820452), (0.3127170, 0.3290312)),
    "redwg": ((0.780308, 0.304253), (0.121595, 1.493994), (0.095612, -0.084589), D65),
    "dgamut": ((0.71, 0.31), (0.21, 0.88), (0.09, -0.08), D65),
    "dwg": ((0.8000, 0.3130), (0.1682, 0.9877), (0.0790, -0.1155), D65),
    "ap1": ((0.713, 0.293), (0.165, 0.830), (0.128, 0.044), ACES_WHITE),
}

_BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])


def _xyz(xy) -> Array:
    x, y = xy
    return np.array([x / y, 1.0, (1 - x - y) / y])


def rgb_to_xyz(name: str) -> Array:
    r, g, b, w = GAMUTS[name]
    p = np.stack([_xyz(r), _xyz(g), _xyz(b)], axis=1)
    s = np.linalg.solve(p, _xyz(w))
    return p * s


def _cat(src_white, dst_white) -> Array:
    if np.allclose(src_white, dst_white, atol=1e-5):
        return np.eye(3)
    s = _BRADFORD @ _xyz(src_white)
    d = _BRADFORD @ _xyz(dst_white)
    return np.linalg.inv(_BRADFORD) @ np.diag(d / s) @ _BRADFORD


def matrix(src: str, dst: str) -> Array:
    """RGB-to-RGB matrix from one gamut to another, with Bradford adaptation between whites."""
    m = np.linalg.inv(rgb_to_xyz(dst)) @ _cat(GAMUTS[src][3], GAMUTS[dst][3]) @ rgb_to_xyz(src)
    return m


def luminance_weights(gamut: str) -> Array:
    return rgb_to_xyz(gamut)[1]


def apply_matrix(m: Array, img: Array) -> Array:
    return img @ m.T


# ---------------------------------------------------------------------------- working spaces
WORKING = {
    "davinci": {"gamut": "dwg", "curve": "davinci_intermediate", "label": "DaVinci Wide Gamut / Intermediate"},
    "acescct": {"gamut": "ap1", "curve": "acescct", "label": "ACEScct (AP1)"},
}


def log_offset_per_stop(working: str) -> float:
    """How far one stop of exposure moves the signal in a working space's log encoding."""
    return _DI["C"] if working == "davinci" else 1.0 / 17.52


def to_working(img: Array, curve: str, gamut: str, working: str) -> Array:
    """Camera code values -> working-space code values."""
    w = WORKING[working]
    lin = CURVES[curve][0](img.astype(np.float64))
    lin = apply_matrix(matrix(gamut, w["gamut"]), lin)
    return CURVES[w["curve"]][1](lin)


def working_to_linear(img: Array, working: str) -> Array:
    return CURVES[WORKING[working]["curve"]][0](img)


# ---------------------------------------------------------------------------- preview display transform
def display_rec709(img_working: Array, working: str) -> Tuple[Array, Array]:
    """Working-space code values -> Rec.709 gamma 2.4 display values, for previews and QC.

    A neutral filmic curve, not Resolve's own tone mapping: Auto Color compares the source and the
    grade through the same transform, so the checks hold even where the look differs slightly.
    Returns (display 0..1, out-of-gamut mask).
    """
    w = WORKING[working]
    lin = working_to_linear(img_working, working)
    lin709 = apply_matrix(matrix(w["gamut"], "rec709"), lin)
    oog = np.any(lin709 < -0.002, axis=-1)
    return _rec709_enc(lin709), oog


# ---------------------------------------------------------------------------- CIELAB and ΔE2000 (display-referred)
def srgb_display_to_lab(disp: Array) -> Array:
    lin = np.clip(disp, 0, 1) ** 2.4
    xyz = apply_matrix(rgb_to_xyz("rec709"), lin)
    wn = _xyz(D65)
    f = xyz / wn
    d = 6 / 29
    f = np.where(f > d ** 3, np.cbrt(f), f / (3 * d * d) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def delta_e2000(lab1: Array, lab2: Array) -> Array:
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    dh = h2p - h1p
    dh = np.where(C1p * C2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lm = (L1 + L2) / 2
    Cmp = (C1p + C2p) / 2
    hs = h1p + h2p
    hm = np.where(C1p * C2p == 0, hs, np.where(np.abs(h1p - h2p) <= 180, hs / 2, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hm - 30)) + 0.24 * np.cos(np.radians(2 * hm))
         + 0.32 * np.cos(np.radians(3 * hm + 6)) - 0.20 * np.cos(np.radians(4 * hm - 63)))
    dtheta = 30 * np.exp(-(((hm - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lm - 50) ** 2 / np.sqrt(20 + (Lm - 50) ** 2)
    Sc = 1 + 0.045 * Cmp
    Sh = 1 + 0.015 * Cmp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))
