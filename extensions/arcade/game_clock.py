"""Use identical native-frame counts for accelerated QA and recorded GUI trials."""
def make_clock(page, animated):
    async def advance(seconds):
        frames = round(seconds * 60)
        if frames:
            await page.evaluate("""async ([count, animated]) => {
                for (let i = 0; i < count; i++) {
                    if (animated) await new Promise(requestAnimationFrame);
                    window.harborTick();
                }
            }""", [frames, animated])
    return advance
