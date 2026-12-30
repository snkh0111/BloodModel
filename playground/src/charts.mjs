// Distances are already computed by Blood. Both axes start at zero.
export function project({ d_plus, d_minus }, width, height) {
  const xMax = Math.max(...d_plus) * 1.08 || 1, yMax = Math.max(...d_minus) * 1.08 || 1;
  const points = Array.from(d_plus, (d, i) => [
    54 + (width - 78) * (d / xMax), height - 42 - (height - 66) * (d_minus[i] / yMax),
  ]);
  return { xMax, yMax, points };
}

export function nearest(points, x, y) {
  let distance = 12 ** 2;
  const hits = [];
  points.forEach(([px, py], i) => {
    const d = (px - x) ** 2 + (py - y) ** 2;
    if (d > distance) return;
    if (d < distance) hits.length = 0;
    distance = d;
    hits.push(i);
  });
  return hits;
}

// ── heat colours ────────────────────────────────────────────────────────────
// The foreground is chosen from the colour actually rendered for a value, so no
// fixed switch point can drift away from the ramp.
const clamp = value => Math.min(1, Math.max(0, Number.isFinite(value) ? value : 0));

export function parseColor(text) {
  const token = String(text).trim();
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(token);
  if (hex) {
    const digits = hex[1].length === 3 ? hex[1].replace(/./g, '$&$&') : hex[1];
    return [0, 2, 4].map(i => parseInt(digits.slice(i, i + 2), 16));
  }
  const rgb = /^rgba?\(([^)]+)\)$/i.exec(token);
  if (!rgb) throw new Error(`Unsupported colour: ${token}`);
  return rgb[1].split(/[ ,/]+/).slice(0, 3).map(Number);
}

const channel = value => {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
};

export function luminance([r, g, b]) {
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Same interpolation as color-mix(in srgb, to p%, from): encoded components.
export function mix(from, to, p) {
  return from.map((value, i) => value + (to[i] - value) * p);
}

export function heatCell(value, palette) {
  // Round first, then measure: the ratio describes the colour that is painted.
  const background = mix(palette.from, palette.to, clamp(value)).map(Math.round);
  const [a, b] = palette.inks;
  const ink = contrast(background, a) >= contrast(background, b) ? a : b;
  return {
    background: `rgb(${background.join(', ')})`,
    color: `rgb(${ink.join(', ')})`,
    ratio: contrast(background, ink),
  };
}

export function readPalette(node) {
  const style = getComputedStyle(node);
  const read = key => parseColor(style.getPropertyValue(key));
  return { from: read('--heat-from'), to: read('--heat-to'), inks: [read('--heat-ink-a'), read('--heat-ink-b')] };
}

export function drawMap(canvas, info, { result, row, rowName, t, select, previewPoint, format }) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return;
  const { xMax, yMax, points } = project(result, width, height);
  const style = getComputedStyle(canvas);
  const color = key => style.getPropertyValue(`--${key}`).trim();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  ctx.font = '11px ui-monospace, Consolas, monospace';
  ctx.strokeStyle = color('line');
  ctx.fillStyle = color('faint');
  ctx.lineWidth = 1;
  const label = n => String(Number(n.toPrecision(3)));
  for (let k = 0; k <= 4; k++) {
    const x = 54 + (width - 78) * k / 4, y = height - 42 - (height - 66) * k / 4;
    ctx.beginPath();
    ctx.moveTo(54, y);
    ctx.lineTo(width - 24, y);
    ctx.moveTo(x, height - 42);
    ctx.lineTo(x, 24);
    ctx.stroke();
    ctx.textAlign = 'right';
    ctx.fillText(label(yMax * k / 4), 44, y + 4, 42);
    ctx.textAlign = 'center';
    ctx.fillText(label(xMax * k / 4), x, height - 23, 44);
  }
  ctx.fillStyle = color('muted');
  ctx.fillText('D+', (width + 30) / 2, height - 4);
  ctx.fillText('D−', 54, 12);

  // Drop lines make the selected option's two distances readable on the axes.
  const [sx, sy] = points[row];
  ctx.setLineDash([3, 3]);
  ctx.strokeStyle = color('blood');
  ctx.beginPath();
  ctx.moveTo(sx, sy);
  ctx.lineTo(sx, height - 42);
  ctx.moveTo(sx, sy);
  ctx.lineTo(54, sy);
  ctx.stroke();
  ctx.setLineDash([]);

  function dot(i, radius, ring = false) {
    ctx.beginPath();
    ctx.arc(...points[i], radius, 0, Math.PI * 2);
    if (ring) ctx.stroke(); else ctx.fill();
  }
  ctx.fillStyle = color('signal');
  points.forEach((_, i) => dot(i, points.length > 200 ? 2 : 4));
  ctx.fillStyle = color('blood');
  result.ranks.forEach((rank, i) => { if (rank === 1) dot(i, 5); });
  ctx.lineWidth = 2;
  ctx.strokeStyle = color('ink');
  dot(row, 9, true);

  function describe(i, count) {
    info.textContent = `${i + 1} · ${rowName(i)} · ${t('rank')} ${result.ranks[i]} · ${t('score')} ${format(result.scores[i])} · D+ ${format(result.d_plus[i])} · D− ${format(result.d_minus[i])}` +
      (count > 1 ? ` · ${count} ${t('cycle')}` : '');
  }
  const selected = nearest(points, ...points[row]);
  const reset = () => {
    previewPoint(null);
    describe(row, selected.length);
  };
  reset();
  canvas.onpointerleave = reset;
  canvas.onpointermove = e => {
    const hits = nearest(points, e.offsetX, e.offsetY);
    if (!hits.length) reset();
    else {
      const hovered = hits.includes(row) ? row : hits[0];
      previewPoint(hovered);
      describe(hovered, hits.length);
    }
  };
  canvas.onclick = e => {
    const hits = nearest(points, e.offsetX, e.offsetY);
    if (hits.length) select(hits[(hits.indexOf(row) + 1) % hits.length]);
  };
}
