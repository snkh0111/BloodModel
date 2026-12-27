"""Deterministic generator for BloodModel's original vector brand assets.

Outputs pure, self-contained SVGs (no external fonts, no scripts, no local paths,
no creator/timestamp metadata) under ``docs/assets/brand/``.
"""
from __future__ import annotations

from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent

BLOOD_RED = "#B42336"
BLOOD_RED_SOFT = "#D94356"
GRAPHITE = "#17191F"
GRAPHITE_PANEL = "#20242D"
LIGHT_BG = "#FAFAFA"
LIGHT_PANEL = "#FFFFFF"
SLATE_LIGHT = "#64748B"
SLATE_DARK = "#94A3B8"
GRID_LIGHT = "#E2E8F0"
GRID_DARK = "#2B313D"
FONT_STACK = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Liberation Sans', sans-serif"
MONO_STACK = "ui-monospace, SFMono-Regular, 'Cascadia Mono', Consolas, monospace"


def icon_group(x: float = 0, y: float = 0, scale: float = 1.0, dark: bool = False) -> str:
    """Return the geometric decision-matrix + ranked-trajectory mark (64x64 base)."""
    bg = GRAPHITE_PANEL if dark else GRAPHITE
    stroke_col = "#343B4A" if dark else "#262A34"
    grid_col = "#3A4252" if dark else "#303643"
    node_muted = "#6E7789"
    node_mid = "#CBD5E1"
    red = BLOOD_RED_SOFT if dark else BLOOD_RED

    return f'''<g transform="translate({x},{y}) scale({scale})">
  <rect x="2" y="2" width="60" height="60" rx="14" fill="{bg}" stroke="{stroke_col}" stroke-width="2"/>
  <!-- Minimal mathematical matrix grid -->
  <line x1="22" y1="14" x2="22" y2="50" stroke="{grid_col}" stroke-width="1.2"/>
  <line x1="42" y1="14" x2="42" y2="50" stroke="{grid_col}" stroke-width="1.2"/>
  <line x1="14" y1="22" x2="50" y2="22" stroke="{grid_col}" stroke-width="1.2"/>
  <line x1="14" y1="42" x2="50" y2="42" stroke="{grid_col}" stroke-width="1.2"/>
  <!-- Subtle matrix bracket hints -->
  <path d="M14,15 H11 V49 H14" fill="none" stroke="{node_muted}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M50,15 H53 V49 H50" fill="none" stroke="{node_muted}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <!-- Background matrix entries -->
  <circle cx="22" cy="22" r="2.8" fill="{node_muted}" opacity="0.55"/>
  <circle cx="32" cy="22" r="2.8" fill="{node_muted}" opacity="0.45"/>
  <circle cx="22" cy="32" r="2.8" fill="{node_muted}" opacity="0.70"/>
  <circle cx="42" cy="32" r="2.8" fill="{node_muted}" opacity="0.55"/>
  <circle cx="32" cy="42" r="2.8" fill="{node_muted}" opacity="0.55"/>
  <circle cx="42" cy="42" r="2.8" fill="{node_muted}" opacity="0.45"/>
  <!-- Rising rank trajectory connecting rank 3 -> 2 -> 1 -->
  <path d="M22,42 L32,32 L42,22" fill="none" stroke="{red}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
  <!-- Ranked nodes -->
  <circle cx="22" cy="42" r="3.9" fill="{node_mid}"/>
  <circle cx="32" cy="32" r="4.2" fill="#FFFFFF"/>
  <circle cx="42" cy="22" r="5.1" fill="{red}"/>
  <circle cx="42" cy="22" r="2.0" fill="#FFFFFF"/>
</g>'''


def write_icon() -> None:
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="BloodModel icon">
{icon_group(0, 0, 1.0, dark=False)}
</svg>
'''
    (OUT_DIR / "bloodmodel-icon.svg").write_text(svg, encoding="utf-8", newline="\n")


def write_logo() -> None:
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 64" width="320" height="64" role="img" aria-label="BloodModel">
{icon_group(0, 0, 1.0, dark=False)}
  <text x="78" y="42" font-family="{FONT_STACK}" font-size="33" font-weight="700" letter-spacing="-0.8" fill="{GRAPHITE}">Blood<tspan fill="{BLOOD_RED}">Model</tspan></text>
</svg>
'''
    (OUT_DIR / "bloodmodel-logo.svg").write_text(svg, encoding="utf-8", newline="\n")


def _grid_pattern(pid: str, stroke: str, step: int = 36) -> str:
    return (
        f'<pattern id="{pid}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
        f'<path d="M {step} 0 L 0 0 0 {step}" fill="none" stroke="{stroke}" stroke-width="0.9"/>'
        f'</pattern>'
    )


def _right_motif(dark: bool, x0: int = 800, y0: int = 44) -> str:
    """Clean geometric motif: decision matrix + 3 adaptive ranking paths."""
    grid = "#2B313D" if dark else "#E2E8F0"
    muted = "#64748B" if dark else "#94A3B8"
    panel = "#1E222B" if dark else "#FFFFFF"
    border = "#303643" if dark else "#E2E8F0"
    red = BLOOD_RED_SOFT if dark else BLOOD_RED
    teal = "#2A9D8F"
    ink = "#E2E8F0" if dark else GRAPHITE

    # Subtle matrix card on the right
    dots = []
    for r in range(4):
        for c in range(4):
            cx = x0 + 36 + c * 32
            cy = y0 + 50 + r * 32
            if (r, c) in {(3, 0), (2, 1), (1, 2), (0, 3)}:
                continue
            dots.append(f'<circle cx="{cx}" cy="{cy}" r="3.4" fill="{muted}" opacity="0.32"/>')
    dots_xml = "\n    ".join(dots)

    return f'''<g>
    <!-- Matrix card -->
    <rect x="{x0}" y="{y0 + 18}" width="168" height="168" rx="14" fill="{panel}" stroke="{border}" stroke-width="1.3"/>
    <path d="M{x0+18},{y0+34} H{x0+12} V{y0+170} H{x0+18}" fill="none" stroke="{muted}" stroke-width="1.6" stroke-linecap="round" opacity="0.65"/>
    <path d="M{x0+150},{y0+34} H{x0+156} V{y0+170} H{x0+150}" fill="none" stroke="{muted}" stroke-width="1.6" stroke-linecap="round" opacity="0.65"/>
    {dots_xml}
    <path d="M{x0+36},{y0+146} L{x0+68},{y0+114} L{x0+100},{y0+82} L{x0+132},{y0+50}" fill="none" stroke="{red}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="{x0+36}" cy="{y0+146}" r="4.4" fill="{muted}"/>
    <circle cx="{x0+68}" cy="{y0+114}" r="4.8" fill="{ink}" opacity="0.72"/>
    <circle cx="{x0+100}" cy="{y0+82}" r="5.1" fill="{ink}" opacity="0.9"/>
    <circle cx="{x0+132}" cy="{y0+50}" r="6.2" fill="{red}"/>
    <circle cx="{x0+132}" cy="{y0+50}" r="2.3" fill="#FFFFFF"/>

    <!-- Three adaptive dispatch paths (abstract vector motif, no noisy labels) -->
    <path d="M{x0+168},{y0+102} C{x0+208},{y0+102} {x0+214},{y0+46} {x0+264},{y0+46}" fill="none" stroke="{teal}" stroke-width="2.4" stroke-linecap="round"/>
    <path d="M{x0+168},{y0+102} L{x0+264},{y0+102}" fill="none" stroke="{muted}" stroke-width="2.4" stroke-linecap="round"/>
    <path d="M{x0+168},{y0+102} C{x0+208},{y0+102} {x0+214},{y0+158} {x0+264},{y0+158}" fill="none" stroke="{red}" stroke-width="2.8" stroke-linecap="round"/>

    <!-- Rank output bars -->
    <rect x="{x0+274}" y="{y0+34}" width="66" height="24" rx="6" fill="{teal}" opacity="0.20" stroke="{teal}" stroke-width="1.2"/>
    <rect x="{x0+284}" y="{y0+43}" width="32" height="6" rx="3" fill="{teal}"/>

    <rect x="{x0+274}" y="{y0+90}" width="66" height="24" rx="6" fill="{panel}" stroke="{border}" stroke-width="1.2"/>
    <rect x="{x0+284}" y="{y0+99}" width="44" height="6" rx="3" fill="{muted}"/>

    <rect x="{x0+274}" y="{y0+146}" width="66" height="24" rx="6" fill="{red}" opacity="0.16" stroke="{red}" stroke-width="1.3"/>
    <rect x="{x0+284}" y="{y0+155}" width="48" height="6" rx="3" fill="{red}"/>

    <!-- Tiny subtle index marks -->
    <circle cx="{x0+264}" cy="{y0+46}" r="3.2" fill="{teal}"/>
    <circle cx="{x0+264}" cy="{y0+102}" r="3.2" fill="{muted}"/>
    <circle cx="{x0+264}" cy="{y0+158}" r="3.6" fill="{red}"/>
    <line x1="{x0+196}" y1="{y0+28}" x2="{x0+196}" y2="{y0+176}" stroke="{grid}" stroke-width="1" stroke-dasharray="3,4" opacity="0.7"/>
  </g>'''


def write_banner(dark: bool) -> None:
    bg = GRAPHITE if dark else LIGHT_BG
    border = "#2B313D" if dark else "#E2E8F0"
    grid = GRID_DARK if dark else GRID_LIGHT
    title_col = "#F8FAFC" if dark else GRAPHITE
    accent = BLOOD_RED_SOFT if dark else BLOOD_RED
    sub_col = SLATE_DARK if dark else SLATE_LIGHT
    pill_bg = "#232833" if dark else "#F1F5F9"
    pill_fg = "#CBD5E1" if dark else "#334155"
    name = "bloodmodel-banner-dark.svg" if dark else "bloodmodel-banner-light.svg"
    pid = "bmGridDark" if dark else "bmGridLight"

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 300" width="1200" height="300" role="img" aria-label="BloodModel — Native mathematical modeling and multi-criteria decision making in Blood">
  <defs>
    {_grid_pattern(pid, grid, 36)}
  </defs>
  <rect x="0.5" y="0.5" width="1199" height="299" rx="18" fill="{bg}" stroke="{border}" stroke-width="1.2"/>
  <rect x="1" y="1" width="1198" height="298" rx="18" fill="url(#{pid})" opacity="0.45"/>
  <!-- Left accent rail -->
  <rect x="0" y="34" width="6" height="232" rx="3" fill="{accent}"/>

  {icon_group(62, 68, 1.35, dark=dark)}

  <text x="172" y="128" font-family="{FONT_STACK}" font-size="60" font-weight="700" letter-spacing="-1.6" fill="{title_col}">Blood<tspan fill="{accent}">Model</tspan></text>
  <text x="174" y="172" font-family="{FONT_STACK}" font-size="22" font-weight="500" fill="{sub_col}">Mathematical modeling &amp; MCDM library in Blood</text>

  <!-- Minimal capability pills -->
  <g font-family="{MONO_STACK}" font-size="13.5" font-weight="500" fill="{pill_fg}">
    <rect x="174" y="200" width="142" height="30" rx="7" fill="{pill_bg}" stroke="{border}"/>
    <text x="245" y="220" text-anchor="middle">Entropy-TOPSIS</text>

    <rect x="328" y="200" width="152" height="30" rx="7" fill="{pill_bg}" stroke="{border}"/>
    <text x="404" y="220" text-anchor="middle">Adaptive Ranking</text>

    <rect x="492" y="200" width="158" height="30" rx="7" fill="{pill_bg}" stroke="{border}"/>
    <text x="571" y="220" text-anchor="middle">Zero Runtime Deps</text>
  </g>

  {_right_motif(dark=dark, x0=798, y0=46)}
</svg>
'''
    (OUT_DIR / name).write_text(svg, encoding="utf-8", newline="\n")


def write_social_preview() -> None:
    """1280x640 candidate GitHub Social Preview SVG (NOT applied to repo settings)."""
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640" width="1280" height="640" role="img" aria-label="BloodModel Social Preview">
  <defs>
    {_grid_pattern("bmSocGrid", GRID_DARK, 44)}
  </defs>
  <rect width="1280" height="640" fill="{GRAPHITE}"/>
  <rect width="1280" height="640" fill="url(#bmSocGrid)" opacity="0.45"/>
  <rect x="0" y="0" width="1280" height="8" fill="{BLOOD_RED}"/>

  {icon_group(96, 132, 1.85, dark=True)}

  <text x="242" y="216" font-family="{FONT_STACK}" font-size="82" font-weight="700" letter-spacing="-2.2" fill="#F8FAFC">Blood<tspan fill="{BLOOD_RED_SOFT}">Model</tspan></text>
  <text x="98" y="318" font-family="{FONT_STACK}" font-size="30" font-weight="500" fill="#CBD5E1">Native mathematical modeling and</text>
  <text x="98" y="360" font-family="{FONT_STACK}" font-size="30" font-weight="500" fill="#CBD5E1">multi-criteria decision making in Blood.</text>

  <line x1="98" y1="422" x2="720" y2="422" stroke="#2D3442" stroke-width="1.5"/>

  <g font-family="{MONO_STACK}" font-size="18" fill="#E2E8F0">
    <text x="98" y="472" fill="{BLOOD_RED_SOFT}" font-weight="700">MCDM</text>
    <text x="168" y="472" fill="#94A3B8">·</text>
    <text x="192" y="472">Numerical Reliability</text>
    <text x="454" y="472" fill="#94A3B8">·</text>
    <text x="478" y="472">Adaptive Ranking</text>
  </g>
  <text x="98" y="548" font-family="{MONO_STACK}" font-size="18" fill="#64748B">github.com/snkh0111/BloodModel</text>

  {_right_motif(dark=True, x0=830, y0=206)}
</svg>
'''
    (OUT_DIR / "bloodmodel-social-preview.svg").write_text(svg, encoding="utf-8", newline="\n")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_icon()
    write_logo()
    write_banner(dark=False)
    write_banner(dark=True)
    write_social_preview()
    for p in sorted(OUT_DIR.glob("*.svg")):
        print(f"WROTE {p.name} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
