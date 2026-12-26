// Wait until running CSS transitions and animations finish, so an accessibility scan reads the colours a person sees
// once the screen is still (axe once caught a pressed button halfway through its colour change: 4.49:1 instead of 5:1).
// Endless animations (spinners) are skipped; the wait is capped at 2 s.
export async function settle(page) {
  await page.evaluate(() => {
    const running = document.getAnimations().filter((a) => {
      const t = a.effect && a.effect.getTiming ? a.effect.getTiming() : {};
      return a.playState === "running" && t.iterations !== Infinity;
    });
    return Promise.race([Promise.allSettled(running.map((a) => a.finished)), new Promise((r) => setTimeout(r, 2000))]);
  });
}
