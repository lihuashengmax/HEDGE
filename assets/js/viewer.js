// Synchronised multi-view mesh viewer: one WebGL canvas, one camera, one scissor viewport per method.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

const ROOT = 'assets/meshes/';
const root = document.getElementById('viewer');
const $ = s => root.querySelector(s);
const tasksEl = $('.vw-tasks'), subEl = $('.vw-subtasks'), samplesEl = $('.vw-samples'), stage = $('.vw-stage'), overlay = $('.vw-overlay');
const canvas = $('.vw-canvas'), hint = $('.vw-hint'), note = $('.vw-note'), colorbar = $('.colorbar');

// Short descriptions shown under the viewer, per task. Edit freely.
const NOTES = {
  pcr: 'The first view is the 40K-point input. Under each method: Chamfer distance to the ground truth (mean of the two point-to-surface distances, 100K samples each way). Error maps use the paper\u2019s colour scale (0 to 0.008).',
  noise: 'The two shapes of Fig. 11: 40K-point inputs with Gaussian noise of standard deviation 0.01, next to the clean points they were made from. Under each method: Chamfer distance (\u00d710\u207b\u00b3, paper protocol). Error maps show each vertex\u2019s distance to the ground truth, from 0 to 0.02.',
  gen: 'Models trained on 100 Thingi10K shapes, tested on DeepFashion3D garments and Synthetic Rooms scenes without fine-tuning. The first view is the input point cloud.',
  detail: 'Detailed statues reconstructed from 2,560K points at resolution 1024, and a Waymo LiDAR street scene. These meshes have several million faces and are simplified for the browser (to 1M faces; the SALS statues keep about 3.5M, since their many non-manifold edges stop further simplification). For the statues, the number under each method is the Chamfer distance (\u00d710\u207b\u00b3, full-resolution meshes, 100K samples each way). Statue error maps show each vertex\u2019s distance to the ground truth, from 0 to 0.001 of the shape\u2019s half-diagonal (the Waymo scene has no ground truth).',
  mc: 'The meshes of Fig. 13. Under each method: compressed size and Chamfer distance (\u00d710\u207b\u00b3). Error maps run from 0 to 0.01.',
  sn: 'The ShapeNet meshes of Fig. 14. Under each method: compressed size and Chamfer distance (\u00d710\u207b\u00b3), as annotated in the paper. Error maps run from 0 to 0.01, as in Fig. 13.',
  repr: 'The Objaverse-XL meshes of Fig. 15. First row: meshes recovered directly from each representation, without any network (surface Chamfer distance and Chamfer distance, \u00d710\u207b\u00b3). Second row: decompressed meshes (compressed size and Chamfer distance, \u00d710\u207b\u00b3). Error maps for both rows run from 0 to 0.01, as in Fig. 13. Simplified to at most 1M faces for the browser.',
};
const DECIMATION_NOTE = ' Very dense meshes are simplified for the browser; the figures in the paper use the full meshes.';

const SURFACE = new THREE.Color('#AFC7D1');
const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);

let manifest, group, sample, mode = 'grid', shade = 'surface';
let pair = { l: null, r: null }, split = 0.5;
const cache = new Map();   // url -> {mesh, wire, progress, ready}
const cells = [];          // {el, method}

// ---------- three ----------
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
renderer.setClearColor(0x000000, 0);
renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 100);
scene.add(camera);
scene.add(new THREE.HemisphereLight(0xffffff, 0x8a96a0, 1.35));
const key = new THREE.DirectionalLight(0xffffff, 1.9); key.position.set(1.2, 1.6, 2.0); camera.add(key);
const rim = new THREE.DirectionalLight(0xdfe9ff, 0.55); rim.position.set(-2, -0.5, -1); camera.add(rim);

// flat shading: normals come from screen-space derivatives, so meshes with inconsistent face orientation
// (common for unsigned-field methods) still shade correctly
const matSurface = new THREE.MeshStandardMaterial({ color: SURFACE, roughness: 0.62, metalness: 0.0, side: THREE.DoubleSide, flatShading: true,
  polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
const matError = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8, metalness: 0, side: THREE.DoubleSide, flatShading: true,
  polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
// input point clouds: round points, sized per cell in render()
const disc = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  g.beginPath(); g.arc(32, 32, 30, 0, Math.PI * 2); g.fillStyle = '#fff'; g.fill(); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; })();
const matPoints = new THREE.PointsMaterial({ color: 0x3D6FB6, map: disc, alphaTest: 0.5, sizeAttenuation: false, size: 2 });
// depth cue: near points light, far points dark, so the cloud reads as a 3D shape rather than a flat silhouette
const depthU = { uNear: { value: 2.6 }, uFar: { value: 4.6 } };
matPoints.onBeforeCompile = sh => {
  Object.assign(sh.uniforms, depthU);
  sh.vertexShader = 'varying float vDepth;\n' + sh.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n  vDepth = -mvPosition.z;');
  sh.fragmentShader = 'uniform float uNear, uFar;\nvarying float vDepth;\n' + sh.fragmentShader.replace('#include <opaque_fragment>',
    'float dq = clamp((vDepth - uNear) / (uFar - uNear), 0.0, 1.0);\n  outgoingLight *= mix(1.6, 0.4, dq);\n#include <opaque_fragment>');
};
const matWire = new THREE.MeshBasicMaterial({ color: 0x16232d, wireframe: true, transparent: true, opacity: 0.12, depthWrite: false });

const controls = new OrbitControls(camera, overlay);
controls.enableDamping = true; controls.dampingFactor = 0.12; controls.rotateSpeed = 0.9;
controls.enableZoom = false; controls.zoomSpeed = 0.8; controls.minDistance = 0.4; controls.maxDistance = 12;
let dirty = true;
controls.addEventListener('change', () => (dirty = true));

// Dragging: never start a text selection or a native drag (either one cancels the pointer and the orbit stops),
// and render at a lower resolution while the view moves so fast drags stay smooth with many meshes on screen.
let interacting = false, settleTimer;
overlay.addEventListener('pointerdown', e => {
  if (e.target.closest('button, select, a')) return;
  e.preventDefault();
  window.getSelection()?.removeAllRanges();
  document.documentElement.classList.add('vw-dragging');
}, { capture: true });
const endDrag = () => document.documentElement.classList.remove('vw-dragging');
window.addEventListener('pointerup', endDrag); window.addEventListener('pointercancel', endDrag);
overlay.addEventListener('dragstart', e => e.preventDefault());
overlay.addEventListener('selectstart', e => e.preventDefault());
controls.addEventListener('start', () => { clearTimeout(settleTimer); interacting = true; dirty = true; });
controls.addEventListener('end', () => { clearTimeout(settleTimer); settleTimer = setTimeout(() => { interacting = false; dirty = true; }, 350); });

// zoom only with Ctrl/Cmd so the page keeps scrolling normally
let hintTimer;
overlay.addEventListener('wheel', e => {
  if (e.ctrlKey || e.metaKey) {
    e.preventDefault();
    const s = Math.exp(e.deltaY * 0.0015);
    const off = camera.position.clone().sub(controls.target).multiplyScalar(s);
    const d = THREE.MathUtils.clamp(off.length(), controls.minDistance, controls.maxDistance);
    camera.position.copy(controls.target).add(off.setLength(d)); dirty = true;
    interacting = true; clearTimeout(settleTimer); settleTimer = setTimeout(() => { interacting = false; dirty = true; }, 350);
  } else {
    hint.textContent = (navigator.platform || '').includes('Mac') ? 'Hold \u2318 and scroll to zoom' : 'Hold Ctrl and scroll to zoom';
    hint.classList.add('on'); clearTimeout(hintTimer); hintTimer = setTimeout(() => hint.classList.remove('on'), 1200);
  }
}, { passive: false });

function resetView() {
  const c = new THREE.Vector3().fromArray(sample.cam);
  // keep the paper's viewing direction, normalise the distance so every shape fills its cell
  const dir = c.lengthSq() > 1e-6 ? c.clone().normalize() : new THREE.Vector3(0, 0, 1);
  camera.position.copy(dir.multiplyScalar(mode === 'grid' ? 3.6 : 3.3));
  camera.up.set(0, 1, 0);
  controls.target.set(0, 0, 0);
  controls.update(); dirty = true;
}

// ---------- loading ----------
function load(url) {
  if (cache.has(url)) return cache.get(url);
  const entry = { mesh: null, wire: null, progress: 0, ready: false, error: false };
  cache.set(url, entry);
  loader.load(ROOT + url + (manifest?.version ? '?v=' + manifest.version : ''), gltf => {
    let src = null;
    gltf.scene.traverse(o => { if ((o.isMesh || o.isPoints) && !src) src = o; });
    const geom = src.geometry;
    geom.deleteAttribute('normal');
    // apply the node transform gltfpack may add for dequantisation
    src.updateWorldMatrix(true, false);
    const mesh = src.isPoints ? new THREE.Points(geom, matPoints) : new THREE.Mesh(geom, matSurface);
    mesh.matrixAutoUpdate = false; mesh.matrix.copy(src.matrixWorld);
    mesh.userData.hasColor = !!geom.attributes.color;
    mesh.visible = false; scene.add(mesh);
    entry.mesh = mesh; entry.ready = true; entry.progress = 1;
    applyShade(entry); refreshCells(); dirty = true;
  }, ev => { if (ev.total) { entry.progress = ev.loaded / ev.total; refreshCells(); } },
  () => { entry.error = true; refreshCells(); });
  return entry;
}

function applyShade(entry) {
  if (!entry.mesh || entry.mesh.isPoints) return;
  const m = entry.mesh;
  m.material = shade === 'error' && m.userData.hasColor ? matError : matSurface;
  if (shade === 'wire') {
    if (!entry.wire) { entry.wire = new THREE.Mesh(m.geometry, matWire); entry.wire.matrixAutoUpdate = false; entry.wire.matrix.copy(m.matrix); entry.wire.visible = false; scene.add(entry.wire); }
  }
}

function evict() {
  // keep meshes of the current sample and the previous one
  const keep = new Set(Object.values(sample.files));
  const keys = [...cache.keys()];
  if (keys.length <= 24) return;
  for (const k of keys) {
    if (keep.has(k)) continue;
    const e = cache.get(k);
    if (e.mesh) { scene.remove(e.mesh); e.mesh.geometry.dispose(); }
    if (e.wire) scene.remove(e.wire);
    cache.delete(k);
    if (cache.size <= 16) break;
  }
}

// ---------- UI building ----------
const isOurs = k => k === group.ours || (group.ours_also || []).includes(k);
const methodLabel = k => group.methods.find(m => m.key === k)?.label || k;
const fmt = (x, d = 2) => Number(x).toFixed(d);

function metricHTML(m) {
  const info = sample.info[m] || {};
  // inputs drawn as a subsample of a larger cloud: give the real size, and say how many points are drawn
  if (info.points_full != null) return `<b>${Math.round(info.points_full / 1000)}K</b>points (${Math.round(info.points / 1000)}K shown)`;
  if (info.points != null) return info.points >= 1e6 ? `<b>${(info.points / 1e6).toFixed(2)}M</b>points` : `<b>${Math.round(info.points / 1000)}K</b>points`;
  if (m === 'GT') return info.faces >= 1e6 ? `<b>${(info.faces / 1e6).toFixed(1)}M</b>faces` : `<b>${(info.faces / 1000).toFixed(info.faces < 10000 ? 1 : 0)}K</b>faces`;
  if (info.kb != null) return `<b>${fmt(info.kb)} KB</b>CD ${fmt(info.cd)}`;
  if (info.scd != null) return `<b>${fmt(info.scd, 3)}</b>Surf. CD \u00b7 CD ${fmt(info.cd, 3)}`;
  if (['pcr', 'detail', 'noise'].includes(group.id) && info.cd != null) return `<b>${fmt(info.cd * 1e3, 3)}</b>Chamfer dist. \u00d710\u207b\u00b3`;
  return info.faces >= 1e6 ? `<b>${(info.faces / 1e6).toFixed(1)}M</b>faces` : `<b>${(info.faces / 1000).toFixed(0)}K</b>faces`;
}

const tasks = () => manifest.tasks || [{ id: 'all', title: '', groups: manifest.groups.map(g => g.id) }];
const taskOf = gid => tasks().find(t => t.groups.includes(gid));
const lastGroup = {};   // task id -> last sub-tab opened

function buildTasks() {
  tasksEl.innerHTML = '';
  tasks().forEach(t => {
    const b = document.createElement('button');
    b.type = 'button'; b.role = 'tab'; b.textContent = t.title; b.dataset.t = t.id;
    b.addEventListener('click', () => selectGroup(lastGroup[t.id] || t.groups[0]));
    tasksEl.append(b);
  });
}

function buildSubtasks() {
  const t = taskOf(group.id);
  subEl.innerHTML = '';
  t.groups.forEach(id => {
    const g = manifest.groups.find(x => x.id === id); if (!g) return;
    const b = document.createElement('button');
    b.type = 'button'; b.role = 'tab'; b.textContent = g.title; b.dataset.g = g.id;
    b.setAttribute('aria-selected', g === group);
    b.addEventListener('click', () => selectGroup(g.id));
    subEl.append(b);
  });
  tasksEl.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.t === t.id));
}

function buildSamples() {
  samplesEl.innerHTML = '';
  const counts = {};
  group.samples.forEach(s => {
    counts[s.dataset] = (counts[s.dataset] || 0) + 1;
    const b = document.createElement('button');
    b.type = 'button'; b.role = 'option'; b.dataset.k = s.key;
    b.setAttribute('aria-selected', s === sample);
    const n = group.samples.filter(x => x.dataset === s.dataset).length;
    const label = s.label || (n > 1 ? `${s.dataset} ${counts[s.dataset]}` : s.dataset);
    b.title = `${s.dataset}: ${s.id}`;
    b.innerHTML = `<img src="${ROOT}thumbs/${s.key}.webp?v=${manifest.version || ''}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph'}))"><span>${label}</span>`;
    b.addEventListener('click', () => selectSample(s.key));
    samplesEl.append(b);
  });
}

function buildCells() {
  overlay.innerHTML = ''; cells.length = 0;
  overlay.classList.toggle('compare', mode === 'compare');
  if (mode === 'grid') {
    // columns from the fullest sample of the group, so every sample keeps the same layout
    const n = Math.max(...group.samples.map(x => group.methods.filter(m => x.files[m.key]).length));
    const wide = stage.clientWidth;
    const cols = wide < 560 ? 2 : wide < 900 ? 3 : n <= 3 ? n : n <= 6 ? 3 : n <= 8 ? 4 : 5;
    overlay.style.setProperty('--cols', cols);
    group.methods.forEach(({ key: m }) => {
      if (!sample.files[m]) {
        // keep the slot when other shapes of this group have the method, so views never shift position
        if (!group.samples.some(x => x.files[m])) return;
        const el = document.createElement('div'); el.className = 'vw-cell vw-empty';
        el.innerHTML = `<div class="vw-label"><span class="vw-name">${methodLabel(m)}</span></div><div class="vw-na">${m === 'GT' ? 'No ground truth for this shape' : 'Not available for this shape'}</div>`;
        overlay.append(el); return;
      }
      const el = document.createElement('div');
      el.className = 'vw-cell' + (isOurs(m) ? ' ours' : '');
      const cmp = !isOurs(m) ? `<button type="button" class="vw-cmp" data-m="${m}">Compare with ours</button>` : '';
      el.innerHTML = `<div class="vw-label"><span class="vw-name">${methodLabel(m)}</span>${cmp}</div><div class="vw-metric">${metricHTML(m)}</div><div class="vw-load"><i></i></div>`;
      overlay.append(el); cells.push({ el, method: m });
    });
    overlay.querySelectorAll('.vw-cmp').forEach(b => {
      b.addEventListener('pointerdown', e => e.stopPropagation());
      b.addEventListener('click', e => { e.stopPropagation(); pair = { l: group.ours, r: b.dataset.m }; setMode('compare'); });
    });
  } else {
    const avail = group.methods.filter(m => sample.files[m.key]);
    if (!pair.l || !sample.files[pair.l]) pair.l = group.ours;
    if (!pair.r || !sample.files[pair.r] || pair.r === pair.l) pair.r = avail.find(m => m.key !== pair.l && m.key !== 'GT' && sample.info[m.key]?.points == null)?.key || 'GT';
    const el = document.createElement('div'); el.className = 'vw-cell';
    const opts = sel => avail.map(m => `<option value="${m.key}"${m.key === sel ? ' selected' : ''}>${m.label}</option>`).join('');
    el.innerHTML = `
      <div class="vw-pick l"><select aria-label="Left method">${opts(pair.l)}</select><div class="vw-pick-metric"></div></div>
      <div class="vw-pick r"><select aria-label="Right method">${opts(pair.r)}</select><div class="vw-pick-metric"></div></div>
      <div class="vw-split"><button type="button" class="vw-handle" aria-label="Drag to move the divider. Arrow keys also work.">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 5 2 10l5 5M13 5l5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg></button></div>
      <div class="vw-load"><i></i></div>`;
    overlay.append(el); cells.push({ el, method: null });
    const [sl, sr] = el.querySelectorAll('select');
    [sl, sr].forEach(s => s.addEventListener('pointerdown', e => e.stopPropagation()));
    sl.addEventListener('change', () => { pair.l = sl.value; ensureLoaded(); updatePickMetrics(); dirty = true; });
    sr.addEventListener('change', () => { pair.r = sr.value; ensureLoaded(); updatePickMetrics(); dirty = true; });
    const h = el.querySelector('.vw-handle');
    const move = e => { const r = el.getBoundingClientRect(); split = THREE.MathUtils.clamp((e.clientX - r.left) / r.width, 0.02, 0.98); placeSplit(); };
    h.addEventListener('pointerdown', e => {
      e.stopPropagation(); h.setPointerCapture(e.pointerId);
      h.addEventListener('pointermove', move);
      h.addEventListener('pointerup', () => h.removeEventListener('pointermove', move), { once: true });
    });
    h.addEventListener('keydown', e => {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { split = THREE.MathUtils.clamp(split + (e.key === 'ArrowLeft' ? -.04 : .04), .02, .98); placeSplit(); e.preventDefault(); }
    });
    placeSplit(); updatePickMetrics();
  }
  refreshCells();
}

function placeSplit() { const s = overlay.querySelector('.vw-split'); if (s) s.style.left = (split * 100) + '%'; dirty = true; }
function updatePickMetrics() {
  const [ml, mr] = overlay.querySelectorAll('.vw-pick-metric');
  if (!ml) return;
  const txt = m => metricHTML(m).replace(/<b>(.*?)<\/b>/, '$1 ').trim();
  ml.textContent = txt(pair.l); mr.textContent = txt(pair.r);
}

function visibleMethods() { return mode === 'grid' ? cells.map(c => c.method) : [pair.l, pair.r]; }

function ensureLoaded() {
  // load the visible methods first (ours, then the rest), then the remaining ones for this sample
  const first = visibleMethods();
  const order = [group.ours, ...first.filter(m => m !== group.ours)];
  order.forEach(m => sample.files[m] && load(sample.files[m]));
  Object.values(sample.files).forEach(u => load(u));
}

function refreshCells() {
  if (mode === 'grid') {
    cells.forEach(c => {
      const e = cache.get(sample.files[c.method]); const bar = c.el.querySelector('.vw-load');
      if (!e || e.ready) { bar.style.display = 'none'; return; }
      bar.style.display = ''; bar.firstChild.style.width = (e.progress * 100) + '%';
    });
  } else if (cells[0]) {
    const es = [pair.l, pair.r].map(m => cache.get(sample.files[m]));
    const bar = cells[0].el.querySelector('.vw-load');
    const ready = es.every(e => e && e.ready);
    bar.style.display = ready ? 'none' : '';
    if (!ready) bar.firstChild.style.width = (es.reduce((a, e) => a + (e ? e.progress : 0), 0) / 2 * 100) + '%';
  }
}

// ---------- selection ----------
function selectGroup(id) {
  group = manifest.groups.find(g => g.id === id);
  lastGroup[taskOf(id).id] = id;
  buildSubtasks();
  pair = { l: null, r: null };
  colorbar.querySelector('.cb-max').textContent = group.emax ?? '';
  const anyDec = group.id !== 'detail' && group.id !== 'repr' && group.samples.some(s => Object.values(s.info).some(i => i.decimated));
  note.textContent = (NOTES[group.id] || '') + (anyDec ? DECIMATION_NOTE : '');
  buildSamples();
  selectSample(group.samples[0].key);
}

function selectSample(k) {
  sample = group.samples.find(s => s.key === k);
  samplesEl.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.k === k));
  const hasErr = !!sample.err;
  const eb = root.querySelector('[data-shade="error"]');
  eb.disabled = !hasErr; eb.title = hasErr ? '' : 'No error maps for this shape';
  if (!hasErr && shade === 'error') setShade('surface');
  colorbar.classList.toggle('off', !hasErr);
  buildCells(); ensureLoaded(); evict(); resetView();
}

function setMode(m) {
  mode = m;
  root.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
  buildCells(); ensureLoaded(); dirty = true;
}
function setShade(s) {
  shade = s;
  root.querySelectorAll('[data-shade]').forEach(b => b.setAttribute('aria-pressed', b.dataset.shade === s));
  cache.forEach(applyShade); dirty = true;
}
root.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
root.querySelectorAll('[data-shade]').forEach(b => b.addEventListener('click', () => setShade(b.dataset.shade)));
root.querySelector('[data-act="reset"]').addEventListener('click', resetView);

// ---------- render ----------
function sizeRenderer() {
  const w = stage.clientWidth, h = stage.clientHeight;
  let dpr = Math.min(window.devicePixelRatio || 1, mode === 'grid' && cells.length > 6 ? 1.5 : 2);
  if (interacting && (mode !== 'grid' || cells.length > 3)) dpr = Math.min(dpr, 1);
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    renderer.setPixelRatio(dpr); renderer.setSize(w, h, false); dirty = true;
  }
}

// point size in drawing-buffer pixels: grows with the cell and with zoom, shrinks for denser clouds
function pointSize(h) {
  const d = camera.position.distanceTo(controls.target); depthU.uNear.value = d - 1; depthU.uFar.value = d + 1;
  const n = sample.info.Input?.points || 40000;
  const zoom = 3.6 / Math.max(camera.position.distanceTo(controls.target), 0.4);
  return THREE.MathUtils.clamp(h * renderer.getPixelRatio() / 320 * Math.sqrt(40000 / n) * Math.sqrt(zoom), 1, 6);
}

function showOnly(url) {
  cache.forEach((e, u) => {
    const on = u === url && e.ready;
    if (e.mesh) e.mesh.visible = on;
    if (e.wire) e.wire.visible = on && shade === 'wire';
  });
}

function render() {
  sizeRenderer();
  const H = stage.clientHeight;
  const sr = stage.getBoundingClientRect();
  renderer.setScissorTest(false); renderer.clear();
  renderer.setScissorTest(true);
  if (mode === 'grid') {
    for (const c of cells) {
      const r = c.el.getBoundingClientRect();
      const x = r.left - sr.left, y = H - (r.bottom - sr.top), w = r.width, h = r.height;
      camera.aspect = w / h; camera.updateProjectionMatrix();
      renderer.setViewport(x, y, w, h); renderer.setScissor(x, y, w, h);
      matPoints.size = pointSize(h);
      showOnly(sample.files[c.method]); renderer.render(scene, camera);
    }
  } else if (cells[0]) {
    const r = cells[0].el.getBoundingClientRect();
    const x = r.left - sr.left, y = H - (r.bottom - sr.top), w = r.width, h = r.height;
    camera.aspect = w / h; camera.updateProjectionMatrix();
    renderer.setViewport(x, y, w, h); matPoints.size = pointSize(h);
    const sx = Math.round(w * split);
    renderer.setScissor(x, y, sx, h); showOnly(sample.files[pair.l]); renderer.render(scene, camera);
    renderer.setScissor(x + sx, y, w - sx, h); showOnly(sample.files[pair.r]); renderer.render(scene, camera);
  }
}

let inView = false;
function tick() {
  if (!inView) return;
  if (controls.update()) dirty = true;
  if (dirty) { dirty = false; render(); }
  requestAnimationFrame(tick);
}
new IntersectionObserver(es => { const was = inView; inView = es[0].isIntersecting; if (inView && !was) { dirty = true; requestAnimationFrame(tick); } }, { rootMargin: '200px' }).observe(stage);
let lastW = 0;
new ResizeObserver(() => {
  const w = stage.clientWidth;
  if (mode === 'grid' && group && Math.abs(w - lastW) > 1) { lastW = w; const cols = w < 560 ? 2 : w < 900 ? 3 : null; if (cols || true) buildCells(); }
  dirty = true;
}).observe(stage);

// ---------- boot ----------
fetch(ROOT + 'manifest.json?t=' + Date.now(), { cache: 'no-store' }).then(r => r.json()).then(m => {
  manifest = m; group = m.groups[0];
  buildTasks(); selectGroup(group.id);
}).catch(() => { note.textContent = 'The meshes could not be loaded. If you opened this file directly from disk, serve the folder over HTTP (for example: python -m http.server).'; });

// Used by tools/make_thumbs.mjs to render sample thumbnails.
window.__salsThumb = async (gid, k, size = 256) => {
  const g = manifest.groups.find(x => x.id === gid), s = g.samples.find(x => x.key === k);
  const m = s.files.GT ? 'GT' : s.files[g.ours] ? g.ours : Object.keys(s.files).find(k => k !== 'Input');
  const e = load(s.files[m]);
  while (!e.ready) await new Promise(r => setTimeout(r, 50));
  const c = new THREE.Vector3().fromArray(s.cam);
  const cam = new THREE.PerspectiveCamera(30, 1, .01, 100);
  cam.position.copy(c.lengthSq() > 1e-6 ? c.normalize().multiplyScalar(3.2) : new THREE.Vector3(0, 0, 3.2)); cam.lookAt(0, 0, 0);
  cam.add(key.clone()); scene.add(cam);
  const r = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  r.outputColorSpace = THREE.SRGBColorSpace; r.setSize(size, size); r.setClearColor(0xf6f8f9, 1);
  const prev = e.mesh.material; e.mesh.material = matSurface; showOnly(s.files[m]);
  r.render(scene, cam); const url = r.domElement.toDataURL('image/webp', 0.9);
  e.mesh.material = prev; scene.remove(cam); r.dispose(); dirty = true;
  return url;
};
