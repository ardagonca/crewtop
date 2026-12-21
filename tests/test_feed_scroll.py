import asyncio

from crewtop.app import CrewtopApp, FeedView


async def test_feed_follows_new_output_unless_the_user_scrolled_up(tmp_path):
    app = CrewtopApp(demo=True, store=tmp_path, web_port=None, scenario="none")
    async with app.run_test(size=(150, 40)) as pilot:
        feed = app.query_one("#feed", FeedView)

        async def settle():
            await asyncio.sleep(0.6)  # Markdown re-renders are throttled
            await pilot.pause()

        reply = {"role": "assistant", "text": "start"}
        for i in range(20):
            feed.upsert({"role": "info", "text": f"line {i}"})
        feed.upsert(reply)
        for i in range(3):  # a streaming answer grows after its widget was mounted
            reply["text"] += "\n\n- item" * 15
            feed.upsert(reply)
            await settle()
        assert feed.max_scroll_y > 0 and feed.scroll_y >= feed.max_scroll_y - 1

        feed.scroll_to(y=0, animate=False)
        await settle()
        feed.upsert({"role": "info", "text": "while reading older lines"})
        await settle()
        assert feed.scroll_y == 0  # not yanked away

        feed.upsert({"role": "user", "text": "new command"})
        await settle()
        assert feed.scroll_y >= feed.max_scroll_y - 1  # sending something jumps back down
