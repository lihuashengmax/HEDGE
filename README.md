# SALS project page

Static page, no build step. Everything (three.js, fonts, figures, meshes) is in this folder, so it works offline and on GitHub Pages as is.

## Preview locally

The mesh viewer loads files with `fetch`, so opening `index.html` by double-clicking will not load the meshes. Serve the folder instead:

```bash
cd project_page
python -m http.server 8765
# open http://localhost:8765
```

## Publish on GitHub Pages

1. Create a new public repository on GitHub, e.g. `SALS` (or put the page in an existing code repo under `docs/`).
2. Push the contents of this folder:
   ```bash
   cd project_page
   git init
   git add .
   git commit -m "Project page"
   git branch -M main
   git remote add origin https://github.com/<your-username>/SALS.git
   git push -u origin main
   ```
3. On GitHub: **Settings → Pages → Build and deployment → Source: Deploy from a branch**, branch `main`, folder `/ (root)` (or `/docs` if you used that). Save.
4. After a minute the page is at `https://<your-username>.github.io/SALS/`. Put that URL in the paper's abstract (`Project Page: \url{...}`).

Size: about 245 MB, mostly `assets/meshes/` (308 GLB files, the largest ~3.5 MB). This is within GitHub's limits (no file over 100 MB, Pages sites under 1 GB). The viewer only downloads the shape that is selected.

## What to edit before going public

All in `index.html`:

| Where | What |
|---|---|
| Buttons with `data-todo` | `href="#"` placeholders for the arXiv paper, code repo and ICLR 2025 conference version |
| `.authors` list | each author's homepage link (`href="#"` now) |
| `.venue` line | "under review at IEEE TPAMI": change once accepted, or remove |
| Abstract / captions | text taken from `main.tex` on 2026-12-26; update when the paper text changes |
| `#bibtex` | placeholder entry; replace with the arXiv / TPAMI BibTeX |

Viewer notes under each task are in `assets/js/viewer.js` (`NOTES`).

Naming: the page uses **HEDGE-PCR** (as in the figures) and **HEDGE-MC**. The `.tex` currently also says HEDGE-PTR and HEDGER-PCR in places; make them consistent and search/replace here.

## Meshes in the viewer

Converted from the paper's figure data in `tpami_vis` (all in each figure's camera frame, so the default view matches the figure):

| Tab | Source | Shapes | Methods |
|---|---|---|---|
| Surface reconstruction (Fig. pcr_1) | `render/*/work/*_err.npz` | 7 | Ours, SALS, PrimitiveUDF, UNDC, GeoUDF, LoSF-UDF, POCO, GIFS, CAP-UDF, GT |
| Garments & indoor scenes (Fig. pcr_2) | `fig_render/{cloth,rooms}__*/work/*.npz` | 2 + 5 (230-1 and 385-2 left out) | Ours, SALS, PrimitiveUDF, UNDC, GeoUDF, GT (garments only) |
| Detailed shapes & LiDAR (Figs. pcr_4, pcr_3) | `fig_render/detail/*`, `fig_render/waymo__banner_L45` | 3 | Ours (Waymo: noise-aug. model), SALS (Waymo), PrimitiveUDF, UNDC, GeoUDF, GT |
| Mesh compression (Figs. meshcom_2/3/4) | `vis_fig5/render_view`, `vis_fig5/render`, `repr_vis/renders_final4`, `repr_vis/renders_cmp` | 15 + 4 ShapeNet + 2 Objaverse-XL | Ours (W1), SIR-SNC, SIR-SNC-32, V-DMC, SparsePCGC, G-PCC, Draco, GT |
| Representation fidelity (Fig. meshcom_3) | `repr_vis/renders_v2/*/work/*.npz` | 2 | DV-Edge R512 / R768, TSDF R512, Points + Poisson, GT |

Not included:
- Ablation meshes (`render_abl`, `vis/`), as requested.
- Noise / sparse-input robustness (Fig. pcr_5): `render_robust` only contains rendered PNGs, no meshes.
- SALS on the two detailed statues: `fig_render/detail/*/work/SALS.npz` are 518 MB and 546 MB and could not be transferred. To add them, run `tools/convert.py` on your machine (see below); it picks them up automatically.
- Neural implicit representation experiment (`ir_1`): that section is commented out in `main.tex`.

Notes:
- "Ours" is the raw network output (`Ours_err.npz`, `W1_err.npz`), not the hole-filled variants. Rerun with `OURS_VARIANT=Ours_holefill W1_VARIANT=W1hf` to switch.
- **Method naming in compression:** the viewer labels the data `SIR-SNC` and `SIR-SNC-32` exactly as the files are named. The RD-curve legend in the paper says SIR-SNC and SIR-SNC-36, please check which is right and edit the labels in `tools/convert.py` (`MC_M`) or directly in `assets/meshes/manifest.json`.
- Waymo: the "Ours" view is `OursAug` (noise-augmented fine-tune), as in the paper figure. There is no UNDC result for Waymo.
- Error-map colours are the per-vertex colours stored in the `_err.npz` files (same scale as the paper). ShapeNet, Objaverse-XL, garments/rooms, detailed shapes and representation sets have no error maps, so the button is disabled there.
- Numbers under each method: reconstruction = `vertex_dist_mean` from `stats.json`; compression = `kb` and `cd` from `stats.json`, except ShapeNet and Objaverse-XL where they were read off `renders_final4/panel.png` and `renders_cmp/panel.png`; representation = surface CD and CD from `repr_vis/metrics.json`.
- Face budgets for the browser: 300K per mesh (1M for detailed shapes, Waymo and representation fidelity). Simplification is quadric (fast-simplification); `manifest.json` lists `faces` and `faces_web` for every mesh.
- Files are glTF with meshopt compression (`gltfpack -cc`), positions quantised to 16 bits.

To add or change shapes, edit the group definitions in `tools/convert.py` and rerun it from this folder:

```bash
pip install numpy scipy trimesh fast-simplification
npm install -g gltfpack
python tools/convert.py assets/meshes          # set SALS_SRC if tpami_vis is not the parent folder
python tools/make_thumbs.py                    # needs the local server running, see the script header
```

## Structure

```
index.html
assets/css/style.css
assets/js/hero.js        live 2D line segment field in the header
assets/js/viewer.js      synchronised multi-view mesh viewer (three.js)
assets/img/              paper figures (webp, from the PDFs in TPAMI_2027/)
assets/meshes/           GLB meshes + manifest.json + thumbs/
assets/vendor/three/     three.js r170 + addons
assets/fonts/            Schibsted Grotesk, Source Serif 4 (OFL)
tools/                   conversion and thumbnail scripts
```

### Input point clouds

`tools/convert_inputs.py` adds the input point cloud of each reconstruction sample as an extra view
("Input points"). It reads `work/Input.npz` (the sphere mesh used for the paper figures), recovers the point
centres and writes `assets/meshes/<group>/<key>/Input.glb`. The ABC/Thingi10K, garment and room inputs are
included. The two statues and the Waymo scene are not: their `Input.npz` files are about 1.2 GB each, too large
to copy here. To add them, run on your computer from `project_page`:

    python tools/convert_inputs.py

(needs numpy and gltfpack, like `convert.py`; it skips samples that already have an input view only if you
remove nothing, so it is safe to re-run).

### Per-shape Chamfer distance

`tools/pcr_chamfer.py` (ABC/Thingi10K) and `tools/detail_chamfer.py` (Wukong, Loong) compute the numbers shown
under each method: mean of the two point-to-surface distances, 100K samples each way, on the full-resolution
meshes. Results are in `tools/pcr_cd.json` and `tools/detail_cd.json` (needs `pip install point-cloud-utils trimesh`).
