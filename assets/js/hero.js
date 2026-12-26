// Live 2D line segment field.
// Curves (one closed, one open, one hugging the closed one to make a thin gap) are intersected with every
// grid edge. Crossed edges store a flag + ratio; each cell's dual vertex is the mean of its edge intersections
// (a cheap stand-in for the QEF); joining the dual vertices of the two cells that share a crossed edge gives the
// extracted surface: edge-based dual contouring in 2D.

const cv = document.getElementById('lsf');
const ctx = cv.getContext('2d');
const css = getComputedStyle(document.documentElement);
const C = {
  grid: css.getPropertyValue('--grid').trim() || '#DCE2E6',
  surface: css.getPropertyValue('--surface').trim() || '#3D6FB6',
  segment: css.getPropertyValue('--segment').trim() || '#E08E0B',
  ink: css.getPropertyValue('--ink').trim() || '#16232D',
  paper: css.getPropertyValue('--paper').trim() || '#F2F4F5',
};
const show = { surface: true, segments: true, mesh: true };
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

let W = 0, H = 0, dpr = 1, step = 30, nx = 0, ny = 0, ox = 0, oy = 0;
let pointer = { x: 0.62, y: 0.52, tx: 0.62, ty: 0.52 };

function resize() {
  const r = cv.getBoundingClientRect();
  dpr = Math.min(window.devicePixelRatio || 1, 2);
  W = r.width; H = r.height;
  cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  step = Math.max(22, Math.min(34, W / 22));
  nx = Math.floor(W / step); ny = Math.floor(H / step);
  ox = (W - nx * step) / 2; oy = (H - ny * step) / 2;
  draw(performance.now());
}

function curves(t) {
  const out = [];
  const s = Math.min(W, H);
  // closed blob, follows the pointer
  const cx = pointer.x * W, cy = pointer.y * H, R = s * 0.26;
  const blob = [];
  for (let i = 0; i <= 160; i++) {
    const a = (i / 160) * Math.PI * 2;
    const r = R * (1 + 0.16 * Math.sin(3 * a + t * 0.00042) + 0.08 * Math.sin(5 * a - t * 0.00031) + 0.05 * Math.cos(2 * a + t * 0.00023));
    blob.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
  }
  out.push(blob);
  // thin shell: an open arc running parallel to the blob at ~0.55 cells -> narrow gap
  const shell = [];
  for (let i = 0; i <= 70; i++) {
    const a = Math.PI * (0.62 + 0.55 * i / 70) + 0.15 * Math.sin(t * 0.00017);
    const r0 = R * (1 + 0.16 * Math.sin(3 * a + t * 0.00042) + 0.08 * Math.sin(5 * a - t * 0.00031) + 0.05 * Math.cos(2 * a + t * 0.00023));
    const r = r0 + step * 0.55;
    shell.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
  }
  out.push(shell);
  // free open curve with two boundary ends
  const open = [];
  const x0 = W * 0.07, x1 = W * 0.42;
  for (let i = 0; i <= 90; i++) {
    const u = i / 90, x = x0 + (x1 - x0) * u;
    const y = H * 0.2 + H * 0.1 * Math.sin(u * 5.2 + t * 0.0005) + H * 0.05 * Math.sin(u * 11 - t * 0.0003) + u * H * 0.12;
    open.push([x, y]);
  }
  out.push(open);
  return out;
}

// intersection of axis-aligned grid edge with polyline segment
function hitH(y, xa, xb, p, q) {            // horizontal edge at y, x in [xa, xb]
  if ((p[1] - y) * (q[1] - y) > 0 || p[1] === q[1]) return -1;
  const u = (y - p[1]) / (q[1] - p[1]);
  const x = p[0] + u * (q[0] - p[0]);
  return x >= xa && x < xb ? (x - xa) / (xb - xa) : -1;
}
function hitV(x, ya, yb, p, q) {
  if ((p[0] - x) * (q[0] - x) > 0 || p[0] === q[0]) return -1;
  const u = (x - p[0]) / (q[0] - p[0]);
  const y = p[1] + u * (q[1] - p[1]);
  return y >= ya && y < yb ? (y - ya) / (yb - ya) : -1;
}

function draw(t) {
  if (!W) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // grid
  ctx.strokeStyle = C.grid; ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 0; i <= nx; i++) { const x = Math.round(ox + i * step) + .5; ctx.moveTo(x, oy); ctx.lineTo(x, oy + ny * step); }
  for (let j = 0; j <= ny; j++) { const y = Math.round(oy + j * step) + .5; ctx.moveTo(ox, y); ctx.lineTo(ox + nx * step, y); }
  ctx.stroke();

  const cs = curves(t);
  const segs = [];
  for (const c of cs) for (let k = 0; k < c.length - 1; k++) segs.push([c[k], c[k + 1]]);
  // bucket segments by grid cell rows/cols for speed
  const hEdges = []; // {i,j, pts:[[x,y]]}
  const vEdges = [];
  const segBoxes = segs.map(([p, q]) => [Math.min(p[0], q[0]), Math.max(p[0], q[0]), Math.min(p[1], q[1]), Math.max(p[1], q[1])]);
  for (let j = 0; j <= ny; j++) {
    const y = oy + j * step;
    for (let i = 0; i < nx; i++) {
      const xa = ox + i * step, xb = xa + step; const pts = [];
      for (let k = 0; k < segs.length; k++) {
        const b = segBoxes[k]; if (b[2] > y || b[3] < y || b[1] < xa || b[0] > xb) continue;
        const r = hitH(y, xa, xb, segs[k][0], segs[k][1]); if (r >= 0) pts.push([xa + r * step, y]);
      }
      if (pts.length) hEdges.push({ i, j, pts });
    }
  }
  for (let i = 0; i <= nx; i++) {
    const x = ox + i * step;
    for (let j = 0; j < ny; j++) {
      const ya = oy + j * step, yb = ya + step; const pts = [];
      for (let k = 0; k < segs.length; k++) {
        const b = segBoxes[k]; if (b[0] > x || b[1] < x || b[3] < ya || b[2] > yb) continue;
        const r = hitV(x, ya, yb, segs[k][0], segs[k][1]); if (r >= 0) pts.push([x, ya + r * step]);
      }
      if (pts.length) vEdges.push({ i, j, pts });
    }
  }

  // dual vertices
  const dual = new Map(); const key = (i, j) => i * 10000 + j;
  const addDual = (i, j, p) => {
    if (i < 0 || j < 0 || i >= nx || j >= ny) return;
    const k = key(i, j); const d = dual.get(k) || { x: 0, y: 0, n: 0 }; d.x += p[0]; d.y += p[1]; d.n++; dual.set(k, d);
  };
  for (const e of hEdges) for (const p of e.pts) { addDual(e.i, e.j - 1, p); addDual(e.i, e.j, p); }
  for (const e of vEdges) for (const p of e.pts) { addDual(e.i - 1, e.j, p); addDual(e.i, e.j, p); }

  // surface
  if (show.surface) {
    ctx.strokeStyle = C.surface; ctx.globalAlpha = .55; ctx.lineWidth = 2; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
    for (const c of cs) { ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]); for (const p of c) ctx.lineTo(p[0], p[1]); ctx.stroke(); }
    ctx.globalAlpha = 1;
  }
  // crossed edges + intersections
  if (show.segments) {
    ctx.strokeStyle = C.segment; ctx.lineWidth = 2.2; ctx.lineCap = 'butt';
    ctx.beginPath();
    for (const e of hEdges) { const y = oy + e.j * step; ctx.moveTo(ox + e.i * step, y); ctx.lineTo(ox + (e.i + 1) * step, y); }
    for (const e of vEdges) { const x = ox + e.i * step; ctx.moveTo(x, oy + e.j * step); ctx.lineTo(x, oy + (e.j + 1) * step); }
    ctx.stroke();
    ctx.fillStyle = C.paper; ctx.strokeStyle = C.segment; ctx.lineWidth = 1.6;
    for (const e of [...hEdges, ...vEdges]) for (const p of e.pts) { ctx.beginPath(); ctx.arc(p[0], p[1], 2.8, 0, Math.PI * 2); ctx.fill(); ctx.stroke(); }
  }
  // extracted surface (edge-based dual contouring)
  if (show.mesh) {
    const dv = (i, j) => { const d = dual.get(key(i, j)); return d ? [d.x / d.n, d.y / d.n] : null; };
    ctx.strokeStyle = C.ink; ctx.lineWidth = 1.6; ctx.beginPath();
    for (const e of hEdges) { const a = dv(e.i, e.j - 1), b = dv(e.i, e.j); if (a && b) { ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); } }
    for (const e of vEdges) { const a = dv(e.i - 1, e.j), b = dv(e.i, e.j); if (a && b) { ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); } }
    ctx.stroke();
    ctx.fillStyle = C.ink;
    for (const d of dual.values()) { ctx.beginPath(); ctx.arc(d.x / d.n, d.y / d.n, 2.1, 0, Math.PI * 2); ctx.fill(); }
  }
}

let running = false, visible = true;
function loop(t) {
  pointer.x += (pointer.tx - pointer.x) * 0.06;
  pointer.y += (pointer.ty - pointer.y) * 0.06;
  draw(reduce ? 0 : t);
  if (visible && !reduce) requestAnimationFrame(loop); else running = false;
}
function start() { if (!running && !reduce) { running = true; requestAnimationFrame(loop); } }

cv.addEventListener('pointermove', e => {
  const r = cv.getBoundingClientRect();
  pointer.tx = Math.min(0.8, Math.max(0.35, (e.clientX - r.left) / r.width));
  pointer.ty = Math.min(0.72, Math.max(0.3, (e.clientY - r.top) / r.height));
  if (reduce) { pointer.x = pointer.tx; pointer.y = pointer.ty; draw(0); }
});
cv.addEventListener('pointerleave', () => { pointer.tx = 0.62; pointer.ty = 0.52; if (reduce) { pointer.x = .62; pointer.y = .52; draw(0); } });

document.querySelectorAll('.lt').forEach(b => b.addEventListener('click', () => {
  const on = b.getAttribute('aria-pressed') !== 'true';
  b.setAttribute('aria-pressed', on); show[b.dataset.layer] = on; draw(reduce ? 0 : performance.now());
}));

new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) start(); }).observe(cv);
new ResizeObserver(resize).observe(cv);
resize(); start();

// nav border once scrolled
const nav = document.querySelector('.nav');
addEventListener('scroll', () => nav.classList.toggle('scrolled', scrollY > 8), { passive: true });
