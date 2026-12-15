import assert from 'node:assert/strict'
import { existsSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { chromium } from 'playwright-core'

const edge = process.env.EDGE_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
assert.ok(existsSync(edge), `Edge not found at ${edge}; set EDGE_PATH`)
const browser = await chromium.launch({ headless: true, executablePath: edge })
const output = resolve('../../.local/game-desk-browser')
mkdirSync(output, { recursive: true })

try {
  for (const [width, height] of [[1366, 768], [1280, 720]]) {
    const page = await browser.newPage({ viewport: { width, height } })
    await page.goto(process.env.GAME_DESK_URL || 'http://127.0.0.1:8600')
    await page.locator('.scorebar').waitFor()
    assert.equal(await page.locator('nav[aria-label="Main views"] button').count(), 2)
    const desk = await page.evaluate(() => ({
      scroll: document.documentElement.scrollHeight,
      viewport: window.innerHeight,
      controlsBottom: document.querySelector('.control-footer').getBoundingClientRect().bottom,
      forecastBottom: document.querySelector('.forecast').getBoundingClientRect().bottom,
    }))
    assert.ok(desk.scroll <= height + 2, `Trader Console scrolls at ${width}×${height}: ${JSON.stringify(desk)}`)
    assert.ok(desk.controlsBottom <= height && desk.forecastBottom <= height,
      `Trader Console clips primary content at ${width}×${height}: ${JSON.stringify(desk)}`)
    if (process.env.LIVE_FORECAST === '1' && width === 1366) {
      await page.locator('.status.ready').waitFor({ timeout: 130000 })
      assert.match(await page.locator('.forecast-footer').innerText(), /500 base/)
      assert.equal(await page.locator('svg[aria-label$="distribution chart"]').count(), 2)
      assert.ok(await page.locator('.chart-block').first().locator('.chart-axis span').count() >= 6)
      process.stdout.write('Live EMR forecast rendered with 500 baseline paths and two charts\n')
      await page.locator('.slider-field input').first().focus()
      await page.keyboard.press('ArrowRight')
      assert.match(await page.locator('.slider-field').first().innerText(), /1\.25/)
      await page.getByRole('button', { name: 'Run comparison' }).click()
      await page.locator('.status.ready').waitFor({ timeout: 130000 })
      assert.match(await page.locator('.forecast-footer').innerText(), /500 base \+ 500 trader/)
      process.stdout.write('Live EMR comparison rendered with 500 paths per side\n')
    }
    await page.screenshot({ path: resolve(output, `desk-${width}x${height}.png`) })

    await page.getByRole('button', { name: 'Intelligence Hub' }).click()
    await page.getByText('Retrieved evidence').waitFor()
    const research = await page.evaluate(() => ({
      scroll: document.documentElement.scrollHeight,
      viewport: window.innerHeight,
      panelBottom: document.querySelector('.research-results').getBoundingClientRect().bottom,
    }))
    assert.ok(research.scroll <= height + 2 && research.panelBottom <= height,
      `Research view scrolls at ${width}×${height}: ${JSON.stringify(research)}`)
    await page.screenshot({ path: resolve(output, `research-${width}x${height}.png`) })
    await page.close()
    process.stdout.write(`${width}×${height}: both views fit the viewport\n`)
  }
} finally {
  await browser.close()
}
