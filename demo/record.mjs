import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { chromium } from 'playwright-core'

const [url, out] = process.argv.slice(2)
if (!out) throw new Error('Usage: node record.mjs URL FRAMES_DIR')
const fps = 20
const seconds = 14
mkdirSync(out, { recursive: true })

const browser = await chromium.launch({ channel: 'chrome' })
const page = await browser.newPage({ viewport: { width: 1200, height: 800 }, deviceScaleFactor: 1.5 })
await page.goto(url)
const stage = page.locator('.ss-stage').first()
await stage.waitFor()
await page.evaluate(() => document.fonts.ready)
const virtual = await page.evaluate(() => Boolean(window.__stageshow?.clock))
if (!virtual) throw new Error('Open the capture page with its virtual clock')
for (let frame = 0; frame < fps * seconds; frame++) {
  await stage.screenshot({ path: join(out, `${String(frame).padStart(4, '0')}.png`) })
  await page.evaluate((n) => window.__stageshow.clock.step(n), 3)
}
await browser.close()
