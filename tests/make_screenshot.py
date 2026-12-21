"""Run: python tests/make_screenshot.py  -> docs/demo.svg, docs/dash.svg"""
import asyncio
from pathlib import Path

from crewtop.app import CrewtopApp


async def main():
    app = CrewtopApp(demo=True)
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.pause(6)
        Path("docs/demo.svg").write_text(app.export_screenshot(), encoding="utf-8")
        await pilot.press("f4")
        await pilot.pause(1)
        Path("docs/dash.svg").write_text(app.export_screenshot(), encoding="utf-8")


asyncio.run(main())
