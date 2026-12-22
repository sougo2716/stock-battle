#!/usr/bin/env python3
"""
Generate kawaii pastel Bear (Sogo) + Bunny (Rico) duo PWA icons (192x192, 512x512, SVG)
using only Python standard library (zlib + struct) — zero external dependencies.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ICONS_DIR = ROOT_DIR / "assets" / "icons"


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png(path: Path, width: int, height: int, rgba_rows: list[bytes]) -> None:
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    compressed = zlib.compress(raw, level=9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def _blend(bg: tuple[float, float, float], fg: tuple[float, float, float], alpha: float) -> tuple[float, float, float]:
    a = max(0.0, min(1.0, alpha))
    return (
        bg[0] * (1.0 - a) + fg[0] * a,
        bg[1] * (1.0 - a) + fg[1] * a,
        bg[2] * (1.0 - a) + fg[2] * a,
    )


def _paint_circle(rgb, px, py, cx, cy, r, fill, stroke=None, stroke_w=0.015):
    d = math.hypot(px - cx, py - cy)
    if d < r + stroke_w:
        if stroke and d > r - stroke_w:
            aa = max(0.0, min(1.0, (stroke_w - abs(d - r)) / 0.012))
            rgb = _blend(rgb, stroke, aa)
        elif d < r:
            aa = max(0.0, min(1.0, (r - d) / 0.010))
            rgb = _blend(rgb, fill, aa)
    return rgb


def _paint_ellipse(rgb, px, py, cx, cy, rx, ry, angle_rad, fill, stroke=None, stroke_w=0.015):
    dx = px - cx
    dy = py - cy
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    lx = dx * ca + dy * sa
    ly = -dx * sa + dy * ca
    val = math.hypot(lx / rx, ly / ry)
    approx_d = (val - 1.0) * min(rx, ry)
    if approx_d < stroke_w:
        if stroke and approx_d > -stroke_w:
            aa = max(0.0, min(1.0, (stroke_w - abs(approx_d)) / 0.012))
            rgb = _blend(rgb, stroke, aa)
        elif approx_d <= 0:
            aa = max(0.0, min(1.0, (-approx_d) / 0.010))
            rgb = _blend(rgb, fill, aa)
    return rgb


def _seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    d2 = dx * dx + dy * dy
    if d2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / d2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _paint_polyline(
    rgb: tuple[float, float, float],
    px: float,
    py: float,
    pts: list[tuple[float, float]],
    color: tuple[float, float, float],
    radius: float = 0.0055,
    closed: bool = False,
) -> tuple[float, float, float]:
    n = len(pts)
    limit = n if closed else n - 1
    min_d = 999.0
    for i in range(limit):
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        d = _seg_dist(px, py, p1[0], p1[1], p2[0], p2[1])
        if d < min_d:
            min_d = d
    if min_d < radius + 0.004:
        aa = max(0.0, min(1.0, (radius + 0.003 - min_d) / 0.006))
        rgb = _blend(rgb, color, aa)
    return rgb


def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _paint_crown(rgb: tuple[float, float, float], px: float, py: float) -> tuple[float, float, float]:
    if not (0.39 <= px <= 0.59 and 0.12 <= py <= 0.27):
        return rgb
    crown_pts = [
        (0.432, 0.250),
        (0.420, 0.172),
        (0.464, 0.208),
        (0.490, 0.148),
        (0.516, 0.208),
        (0.560, 0.172),
        (0.548, 0.250),
    ]
    if _point_in_poly(px, py, crown_pts):
        rgb = _blend(rgb, (251.0, 191.0, 36.0), 1.0)
    return _paint_polyline(rgb, px, py, crown_pts, (217.0, 119.0, 6.0), radius=0.0055, closed=True)


def _paint_smile(
    rgb: tuple[float, float, float],
    px: float,
    py: float,
    cx: float,
    cy: float,
) -> tuple[float, float, float]:
    if abs(px - cx) > 0.04 or abs(py - cy) > 0.03:
        return rgb
    smile_pts = [
        (cx - 0.022, cy - 0.003),
        (cx - 0.011, cy + 0.007),
        (cx, cy + 0.010),
        (cx + 0.011, cy + 0.007),
        (cx + 0.022, cy - 0.003),
    ]
    return _paint_polyline(rgb, px, py, smile_pts, (42.0, 36.0, 56.0), radius=0.0045, closed=False)


def render_icon(size: int) -> list[bytes]:
    rows: list[bytes] = []
    for y in range(size):
        py = (y + 0.5) / size
        row = bytearray(size * 4)
        for x in range(size):
            px = (x + 0.5) / size

            # Soft split pastel sky-to-blush backdrop
            rgb = (251.0, 249.0, 253.0)
            d_blue = math.hypot(px - 0.25, py - 0.30)
            d_pink = math.hypot(px - 0.75, py - 0.70)
            rgb = _blend(rgb, (186.0, 230.0, 253.0), max(0.0, 1.0 - d_blue / 0.75) ** 1.6 * 0.55)
            rgb = _blend(rgb, (251.0, 207.0, 232.0), max(0.0, 1.0 - d_pink / 0.75) ** 1.6 * 0.55)

            # Bear (left, Sogo)
            rgb = _paint_circle(rgb, px, py, 0.20, 0.37, 0.065, (186, 230, 253), (14, 165, 233), 0.012)
            rgb = _paint_circle(rgb, px, py, 0.42, 0.37, 0.065, (186, 230, 253), (14, 165, 233), 0.012)
            rgb = _paint_ellipse(rgb, px, py, 0.31, 0.56, 0.165, 0.155, 0.0, (224, 242, 254), (14, 165, 233), 0.013)
            rgb = _paint_ellipse(rgb, px, py, 0.23, 0.58, 0.032, 0.020, 0.0, (251, 207, 232))
            rgb = _paint_ellipse(rgb, px, py, 0.39, 0.58, 0.032, 0.020, 0.0, (251, 207, 232))
            rgb = _paint_circle(rgb, px, py, 0.26, 0.53, 0.018, (42, 36, 56))
            rgb = _paint_circle(rgb, px, py, 0.36, 0.53, 0.018, (42, 36, 56))
            rgb = _paint_ellipse(rgb, px, py, 0.31, 0.575, 0.040, 0.028, 0.0, (255, 255, 255))
            rgb = _paint_circle(rgb, px, py, 0.31, 0.568, 0.014, (42, 36, 56))
            rgb = _paint_smile(rgb, px, py, 0.31, 0.592)

            # Bunny (right, Rico)
            rgb = _paint_ellipse(rgb, px, py, 0.62, 0.30, 0.042, 0.115, -0.18, (252, 231, 243), (236, 72, 153), 0.012)
            rgb = _paint_ellipse(rgb, px, py, 0.76, 0.30, 0.042, 0.115, 0.18, (252, 231, 243), (236, 72, 153), 0.012)
            rgb = _paint_ellipse(rgb, px, py, 0.69, 0.56, 0.160, 0.150, 0.0, (252, 231, 243), (236, 72, 153), 0.013)
            rgb = _paint_ellipse(rgb, px, py, 0.61, 0.585, 0.032, 0.020, 0.0, (253, 164, 175))
            rgb = _paint_ellipse(rgb, px, py, 0.77, 0.585, 0.032, 0.020, 0.0, (253, 164, 175))
            rgb = _paint_circle(rgb, px, py, 0.64, 0.535, 0.018, (42, 36, 56))
            rgb = _paint_circle(rgb, px, py, 0.74, 0.535, 0.018, (42, 36, 56))
            rgb = _paint_circle(rgb, px, py, 0.69, 0.568, 0.014, (236, 72, 153))
            rgb = _paint_smile(rgb, px, py, 0.69, 0.592)

            # Golden crown between Bear & Bunny (matching SVG)
            rgb = _paint_crown(rgb, px, py)

            off = x * 4
            row[off] = int(max(0, min(255, round(rgb[0]))))
            row[off + 1] = int(max(0, min(255, round(rgb[1]))))
            row[off + 2] = int(max(0, min(255, round(rgb[2]))))
            row[off + 3] = 255
        rows.append(bytes(row))
    return rows


def main() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)

    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bgPastel" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#E0F2FE"/>
      <stop offset="50%" stop-color="#FBF9FD"/>
      <stop offset="100%" stop-color="#FCE7F3"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="116" fill="url(#bgPastel)"/>
  <g transform="translate(214, 72)">
    <path d="M12 58 L2 14 L28 36 L42 6 L56 36 L82 14 L72 58 Z" fill="#FBBF24" stroke="#D97706" stroke-width="8" stroke-linejoin="round"/>
  </g>
  <!-- Sogo Bear -->
  <g transform="translate(64, 154)">
    <circle cx="42" cy="48" r="32" fill="#BAE6FD" stroke="#0EA5E9" stroke-width="10"/>
    <circle cx="154" cy="48" r="32" fill="#BAE6FD" stroke="#0EA5E9" stroke-width="10"/>
    <rect x="14" y="40" width="168" height="156" rx="76" fill="#E0F2FE" stroke="#0EA5E9" stroke-width="11"/>
    <ellipse cx="52" cy="134" rx="16" ry="10" fill="#FBCFE8"/>
    <ellipse cx="144" cy="134" rx="16" ry="10" fill="#FBCFE8"/>
    <circle cx="72" cy="112" r="10" fill="#2A2438"/>
    <circle cx="124" cy="112" r="10" fill="#2A2438"/>
    <ellipse cx="98" cy="132" rx="22" ry="16" fill="#FFFFFF"/>
    <circle cx="98" cy="127" r="7" fill="#2A2438"/>
    <path d="M88 140 Q98 148 108 140" fill="none" stroke="#2A2438" stroke-width="7" stroke-linecap="round"/>
  </g>
  <!-- Rico Bunny -->
  <g transform="translate(256, 134)">
    <ellipse cx="64" cy="44" rx="22" ry="54" transform="rotate(-10 64 44)" fill="#FCE7F3" stroke="#EC4899" stroke-width="10"/>
    <ellipse cx="132" cy="44" rx="22" ry="54" transform="rotate(10 132 44)" fill="#FCE7F3" stroke="#EC4899" stroke-width="10"/>
    <rect x="14" y="64" width="168" height="152" rx="74" fill="#FCE7F3" stroke="#EC4899" stroke-width="11"/>
    <ellipse cx="52" cy="154" rx="16" ry="10" fill="#FDA4AF" opacity="0.8"/>
    <ellipse cx="144" cy="154" rx="16" ry="10" fill="#FDA4AF" opacity="0.8"/>
    <circle cx="72" cy="132" r="10" fill="#2A2438"/>
    <circle cx="124" cy="132" r="10" fill="#2A2438"/>
    <circle cx="98" cy="146" r="7" fill="#EC4899"/>
    <path d="M88 158 Q98 166 108 158" fill="none" stroke="#2A2438" stroke-width="7" stroke-linecap="round"/>
  </g>
</svg>
"""
    (ICONS_DIR / "icon.svg").write_text(svg, encoding="utf-8")

    for sz in (192, 512):
        rows = render_icon(sz)
        write_png(ICONS_DIR / f"icon-{sz}.png", sz, sz, rows)
        print(f"Generated {ICONS_DIR / f'icon-{sz}.png'}")


if __name__ == "__main__":
    main()
