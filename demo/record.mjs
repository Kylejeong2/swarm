import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { chromium } from 'playwright-core'

const [url, out] = process.argv.slice(2)
if (!out) throw new Error('Usage: node record.mjs URL FRAMES_DIR')
const fps = 30
const frames = Math.round(fps * 11)
const workers = 4
mkdirSync(out, { recursive: true })

async function record(start, end) {
  const browser = await chromium.launch({ channel: 'chrome' })
  const page = await browser.newPage({ viewport: { width: 1200, height: 800 }, deviceScaleFactor: 2 })
  await page.goto(url)
  const stage = page.locator('.ss-stage').first()
  await stage.waitFor()
  await page.evaluate(() => document.fonts.ready)
  const clip = await stage.boundingBox()
  for (let frame = 0; frame < end; frame++) {
    if (frame >= start) {
      await page.screenshot({ path: join(out, `${String(frame).padStart(4, '0')}.png`), clip })
    }
    await page.evaluate((steps) => window.__stageshow.clock.step(steps), 60 / fps)
  }
  await browser.close()
}

const share = Math.ceil(frames / workers)
await Promise.all(
  Array.from({ length: workers }, (_, i) => record(i * share, Math.min(frames, (i + 1) * share))),
)
