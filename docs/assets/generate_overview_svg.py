"""Generate reproducible static SVG overview graphic from real BloodModel outputs.

Reads validation/case.csv and validation/expected.json (never modifies them) and
writes docs/assets/overview.svg with zero third-party dependencies.
"""
from __future__ import annotations

import csv
from decimal import Decimal as D, getcontext
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
VALIDATION = ROOT / "validation"
OUT = Path(__file__).resolve().parent / "overview.svg"


def compute_equal_weights() -> dict[str, dict[str, D]]:
    getcontext().prec = 50
    with (VALIDATION / "case.csv").open(encoding="utf-8-sig") as f:
        _, *rows = csv.reader(f)
    names = [r[0] for r in rows]
    cols = list(zip(*[[D(v) for v in r[1:]] for r in rows]))
    z_cols = []
    for col, benefit in zip(cols, [True, False]):
        lo, hi = min(col), max(col)
        z_cols.append([(x - lo if benefit else hi - x) / (hi - lo) for x in col])
    w = [D("0.5"), D("0.5")]
    out = {}
    scores = []
    for name, row in zip(names, zip(*z_cols)):
        dp = sum(((D(1) - x) * wi) ** 2 for x, wi in zip(row, w)).sqrt()
        dm = sum((x * wi) ** 2 for x, wi in zip(row, w)).sqrt()
        sc = dm / (dp + dm)
        scores.append((name, sc))
    for name, sc in scores:
        rank = 1 + sum(1 for _, other in scores if other - sc > D("1e-12"))
        out[name] = {"score": sc, "rank": rank}
    return out


def main() -> None:
    expected = json.loads((VALIDATION / "expected.json").read_text(encoding="utf-8"))
    eq = compute_equal_weights()
    ent_w_perf = float(expected["weights"][0])
    ent_w_cost = float(expected["weights"][1])
    ent_rows = {
        r["id"]: {"score": float(r["score"]), "rank": int(r["rank"])}
        for r in expected["results"]
    }

    # Layout geometry
    w, h = 920, 356
    bar_x = 128
    bar_max_w = 248

    def bar_width(val: float) -> float:
        return round(val * bar_max_w, 2)

    # Panel 1 (left): Equal vs Entropy weights
    # Panel 2 (right): Equipment scores & ranks (A, B, C)
    items = [
        ("A", "60 / 100", float(eq["A"]["score"]), int(eq["A"]["rank"]), ent_rows["A"]["score"], ent_rows["A"]["rank"]),
        ("B", "75 / 130", float(eq["B"]["score"]), int(eq["B"]["rank"]), ent_rows["B"]["score"], ent_rows["B"]["rank"]),
        ("C", "90 / 140", float(eq["C"]["score"]), int(eq["C"]["rank"]), ent_rows["C"]["score"], ent_rows["C"]["rank"]),
    ]

    score_rows_svg = []
    y0 = 154
    row_gap = 56
    for idx, (name, raw, eq_s, eq_r, en_s, en_r) in enumerate(items):
        y = y0 + idx * row_gap
        eq_w = round(eq_s * bar_max_w, 2)
        en_w = round(en_s * bar_max_w, 2)
        en_color = "#e05252" if en_r == 1 else "#9aa5b1"
        rank_badge_bg = "#3d1d22" if en_r == 1 else "#21262d"
        rank_badge_fg = "#ff7b72" if en_r == 1 else "#c9d1d9"
        rank_badge_bd = "#e05252" if en_r == 1 else "#30363d"
        score_rows_svg.append(f"""
    <text x="488" y="{y + 12}" fill="#e6edf3" font-size="14" font-weight="600">{name}</text>
    <text x="488" y="{y + 28}" fill="#8b949e" font-size="10.5">{raw}</text>
    <rect x="556" y="{y}" width="{bar_max_w}" height="12" rx="3" fill="#21262d"/>
    <rect x="556" y="{y}" width="{eq_w}" height="12" rx="3" fill="#58a6ff" fill-opacity="0.82"/>
    <text x="{556 + eq_w + 7:.1f}" y="{y + 10}" fill="#8b949e" font-size="10.5">{eq_s:.4f}  #{eq_r}</text>
    <rect x="556" y="{y + 17}" width="{bar_max_w}" height="12" rx="3" fill="#21262d"/>
    <rect x="556" y="{y + 17}" width="{en_w}" height="12" rx="3" fill="{en_color}"/>
    <text x="{556 + en_w + 7:.1f}" y="{y + 27}" fill="#e6edf3" font-size="10.5" font-weight="600">{en_s:.4f}</text>
    <rect x="854" y="{y + 13}" width="32" height="19" rx="9" fill="{rank_badge_bg}" stroke="{rank_badge_bd}" stroke-width="1"/>
    <text x="870" y="{y + 26}" fill="{rank_badge_fg}" font-size="10.5" font-weight="600" text-anchor="middle">#{en_r}</text>""")

    eq_pw = round(0.5 * 290, 2)
    eq_cw = round(0.5 * 290, 2)
    en_pw = round(ent_w_perf * 290, 2)
    en_cw = round(ent_w_cost * 290, 2)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="bm-title bm-desc">
  <title id="bm-title">BloodModel v0.1.0 — Entropy-TOPSIS Decision Workflow and Equipment Example</title>
  <desc id="bm-desc">Computed comparison on validation/case.csv (3 devices: A, B, C; performance (benefit), cost (cost)). Equal weights [0.5000, 0.5000] tie A and C at rank 1 (score 0.5000). Shannon entropy weights [{ent_w_perf:.4f}, {ent_w_cost:.4f}] place A first (0.5642), C second (0.4358), and B third (0.3529).</desc>
  <defs>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#e05252"/>
      <stop offset="100%" stop-color="#58a6ff"/>
    </linearGradient>
    <style>
      text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <!-- Outer card -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <rect x="1" y="1" width="{w - 2}" height="4" rx="2" fill="url(#accent)"/>

  <!-- Header -->
  <text x="32" y="42" fill="#f0f6fc" font-size="22" font-weight="700" letter-spacing="-0.3">BloodModel</text>
  <rect x="166" y="25" width="52" height="20" rx="10" fill="#21262d" stroke="#30363d"/>
  <text x="192" y="39" fill="#c9d1d9" font-size="11" font-weight="600" text-anchor="middle" class="mono">v0.1.0</text>
  <text x="32" y="63" fill="#8b949e" font-size="12.5">Native Blood MCDM library · Min-max normalization · Shannon entropy weighting · TOPSIS</text>
  <text x="888" y="40" fill="#8b949e" font-size="11" text-anchor="end" class="mono">Blood 0.0.23 · zero runtime deps</text>
  <text x="888" y="59" fill="#ff7b72" font-size="11" text-anchor="end" class="mono">301 cases · 147,964 checks · 58 tests</text>

  <!-- Pipeline strip -->
  <line x1="32" y1="80" x2="888" y2="80" stroke="#21262d" stroke-width="1"/>
  <g font-size="11.5" font-weight="600" text-anchor="middle">
    <rect x="32" y="92" width="176" height="26" rx="6" fill="#161b22" stroke="#30363d"/>
    <text x="120" y="109" fill="#c9d1d9" class="mono">1. DecisionMatrix</text>
    <text x="224" y="109" fill="#6e7681">→</text>
    <rect x="240" y="92" width="184" height="26" rx="6" fill="#161b22" stroke="#30363d"/>
    <text x="332" y="109" fill="#c9d1d9" class="mono">2. normalize()</text>
    <text x="440" y="109" fill="#6e7681">→</text>
    <rect x="456" y="92" width="206" height="26" rx="6" fill="#161b22" stroke="#30363d"/>
    <text x="559" y="109" fill="#c9d1d9" class="mono">3. entropy_weights()</text>
    <text x="678" y="109" fill="#6e7681">→</text>
    <rect x="694" y="92" width="194" height="26" rx="6" fill="#1e1417" stroke="#e05252" stroke-opacity="0.7"/>
    <text x="791" y="109" fill="#ff7b72" class="mono">4. topsis() &amp; ranks</text>
  </g>

  <!-- Left panel: Criterion weights -->
  <rect x="32" y="130" width="420" height="190" rx="8" fill="#161b22" stroke="#30363d"/>
  <text x="50" y="154" fill="#f0f6fc" font-size="13" font-weight="600">Criterion weights (validation/case.csv)</text>
  <text x="50" y="171" fill="#8b949e" font-size="10.5">Sample dispersion shifts weight from performance (+) to cost (−)</text>

  <!-- Legend -->
  <rect x="50" y="186" width="10" height="10" rx="2" fill="#58a6ff" fill-opacity="0.82"/>
  <text x="65" y="195" fill="#c9d1d9" font-size="11">Performance (+)</text>
  <rect x="164" y="186" width="10" height="10" rx="2" fill="#e05252"/>
  <text x="179" y="195" fill="#c9d1d9" font-size="11">Cost (−)</text>

  <!-- Equal weight bar -->
  <text x="50" y="220" fill="#8b949e" font-size="11">Equal</text>
  <rect x="{bar_x}" y="208" width="{eq_pw}" height="18" rx="3" fill="#58a6ff" fill-opacity="0.82"/>
  <rect x="{bar_x + eq_pw + 2:.2f}" y="208" width="{eq_cw - 2:.2f}" height="18" rx="3" fill="#e05252" fill-opacity="0.88"/>
  <text x="{bar_x + eq_pw / 2:.1f}" y="221" fill="#0d1117" font-size="10.5" font-weight="700" text-anchor="middle">50.0%</text>
  <text x="{bar_x + eq_pw + eq_cw / 2:.1f}" y="221" fill="#0d1117" font-size="10.5" font-weight="700" text-anchor="middle">50.0%</text>

  <!-- Entropy weight bar -->
  <text x="50" y="256" fill="#e6edf3" font-size="11" font-weight="600">Entropy</text>
  <rect x="{bar_x}" y="244" width="{en_pw}" height="18" rx="3" fill="#58a6ff" fill-opacity="0.82"/>
  <rect x="{bar_x + en_pw + 2:.2f}" y="244" width="{en_cw - 2:.2f}" height="18" rx="3" fill="#e05252"/>
  <text x="{bar_x + en_pw / 2:.1f}" y="257" fill="#0d1117" font-size="10.5" font-weight="700" text-anchor="middle">{ent_w_perf * 100:.2f}%</text>
  <text x="{bar_x + en_pw + en_cw / 2:.1f}" y="257" fill="#0d1117" font-size="10.5" font-weight="700" text-anchor="middle">{ent_w_cost * 100:.2f}%</text>

  <!-- Entropy note -->
  <text x="50" y="287" fill="#8b949e" font-size="10.5" class="mono">H(perf) = {float(expected["entropy"][0]):.6f}   H(cost) = {float(expected["entropy"][1]):.6f}</text>
  <text x="50" y="305" fill="#6e7681" font-size="10">Entropy weights reflect sample dispersion, not stakeholder preference.</text>

  <!-- Right panel: Scores & ranks -->
  <rect x="468" y="130" width="420" height="190" rx="8" fill="#161b22" stroke="#30363d"/>
  <text x="488" y="146" fill="#f0f6fc" font-size="12.5" font-weight="600" dy="0">Alternative scores &amp; ranks</text>
  <rect x="708" y="137" width="8" height="8" rx="2" fill="#58a6ff" fill-opacity="0.82"/>
  <text x="720" y="145" fill="#8b949e" font-size="10">Equal</text>
  <rect x="762" y="137" width="8" height="8" rx="2" fill="#e05252"/>
  <text x="774" y="145" fill="#8b949e" font-size="10">Entropy (#1 red)</text>
  {"".join(score_rows_svg)}

  <!-- Footer -->
  <text x="32" y="340" fill="#6e7681" font-size="10.5" class="mono">Source: validation/case.csv + validation/expected.json (50-digit Python Decimal) · Regenerate: python3 docs/assets/generate_overview_svg.py</text>
</svg>
"""
    OUT.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
