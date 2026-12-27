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
  ctx.font = '12px system-ui';
  ctx.strokeStyle = color('line');
  ctx.fillStyle = color('muted');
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
  ctx.fillText('D+', (width + 30) / 2, height - 4);
  ctx.fillText('D−', 54, 12);
  function dot(i, radius, ring = false) {
    ctx.beginPath();
    ctx.arc(...points[i], radius, 0, Math.PI * 2);
    if (ring) ctx.stroke(); else ctx.fill();
  }
  ctx.fillStyle = color('bar');
  points.forEach((_, i) => dot(i, points.length > 200 ? 2 : 4));
  ctx.fillStyle = color('red');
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
