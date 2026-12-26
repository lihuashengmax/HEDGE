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

Size: about 69 MB, mostly `assets/meshes/` (134 GLB files, the largest ~1.6 MB). This is within GitHub's limits (no file over 100 MB, Pages sites under 1 GB).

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

Converted from the paper's figure data in `tpami_vis`:

| Task | Source | Methods |
|---|---|---|
| Surface reconstruction (7 shapes) | `render/*/work/*_err.npz` | Ours, SALS, PrimitiveUDF, UNDC, GeoUDF, LoSF-UDF, POCO, GIFS, CAP-UDF, GT |
| Garments & indoor scenes (4) | `fig_render/{cloth,rooms}__*/work/*.npz` | Ours, SALS, PrimitiveUDF, UNDC, GeoUDF, GT (garments only) |
| Mesh compression (6) | `vis_fig5/render_view/*/work/*_err.npz` | Ours (W1), SIR-SNC, V-DMC, SparsePCGC, G-PCC, Draco, GT |

- "Ours" is the raw network output (`Ours_err.npz`, `W1_err.npz`), not the hole-filled variants. To use those, rerun with `OURS_VARIANT=Ours_holefill W1_VARIANT=W1hf`.
- The error-map colours are the per-vertex colours already stored in the `_err.npz` files (same scale as the paper).
- Numbers under each method: reconstruction shows `vertex_dist_mean` from each sample's `stats.json`; compression shows `kb` and `cd` from `stats.json`.
- Meshes above 300K faces are simplified (quadric) for the browser, and the page says so. None of our meshes needed it. Affected: SparsePCGC (all 6 compression shapes), SIR-SNC and V-DMC on some shapes, SALS / POCO / LoSF-UDF / CAP-UDF on a few reconstruction shapes, and the dragon GT. `assets/meshes/manifest.json` lists `faces` and `faces_web` for every mesh.
- Files are glTF with meshopt compression (`gltfpack -cc`), positions quantised to 16 bits.

To add or change shapes, edit the sample lists in `tools/convert.py` and rerun it from this folder:

```bash
pip install numpy scipy trimesh fast-simplification
npm install -g gltfpack
python tools/convert.py assets/meshes
python tools/make_thumbs.py      # needs the local server running, see the script header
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
