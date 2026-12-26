"""Render one thumbnail per sample for the viewer's shape strip.
   1) from project_page:  python -m http.server 8765
   2) in another shell:    pip install playwright && playwright install chromium
                           python tools/make_thumbs.py
"""
import asyncio, base64, json
from playwright.async_api import async_playwright
async def main():
    man=json.load(open('./assets/meshes/manifest.json'))
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width':1200,'height':900})
        await pg.goto('http://localhost:8765/index.html'); await pg.wait_for_timeout(1500)
        for g in man['groups']:
            for s in g['samples']:
                url = await pg.evaluate(f"window.__salsThumb('{g['id']}','{s['key']}', 224)")
                open(f"./assets/meshes/thumbs/{s['key']}.webp",'wb').write(base64.b64decode(url.split(',')[1]))
                print(s['key'])
        await b.close()
asyncio.run(main())
