// Start via tests/run_calibration_browser.py. No April prompts or user decisions.
import assert from 'node:assert/strict'
import { join } from 'node:path'
import { chromium } from 'playwright-core'

const [url, output] = process.argv.slice(2)
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const browser = await chromium.launch({
  headless: true, executablePath: process.env.EDGE_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
})
try {
  const page = await browser.newPage({viewport: {width:1366, height:768}})
  const errors = []
  let submissions = 0
  page.on('pageerror', err => errors.push(err.message))
  page.on('request', req => { if (req.method() === 'POST') submissions++ })
  const button = name => page.getByRole('button', { name, exact:true })
  const receive = () => page.waitForResponse(async response =>
    response.url().startsWith(url + '/api/forecast/') && (await response.json()).status !== 'pending',
    { timeout: 45000 })
  const next = async action => {
    const done = receive()
    await action()
    const payload = await (await done).json()
    assert.equal(payload.status, 'ready', payload.error)
    await page.locator('.status.ready').waitFor()
    return payload.result
  }
  const snapshot = await (await page.request.get(url + '/api/game')).json()
  assert.equal(snapshot.model_version, 'calibration_v5')
  assert.equal(snapshot.states.length, 4)
  assert.doesNotMatch(JSON.stringify(snapshot), /home_final|away_final|actual|factors|baseline/)
  const lookup = ['q1_open','q2_mid','q3_open','q4_late']
  for (let i=0; i<4; i++) {
    const result = await next(() => i === 0 ? page.goto(url) : button('Q' + (i+1)).click())
    assert.equal(result.checkpoint, lookup[i])
    assert.equal(result.baseline.runs, 500)
    assert.ok(result.baseline.path_ess > 0 && result.baseline.path_ess <= 500)
    assert.equal(result.scenario, undefined)
    await page.getByText('Baseline active').waitFor()
    const intervals = page.locator('.forecast-range b')
    const check = async side => {
      const expected = ['margin','total'].map(key => side[key + '_p10'] + ' to ' + side[key + '_p90'])
      assert.deepEqual(await intervals.allTextContents(), expected)
    }
    const count = submissions
    await check(result.baseline)
    await button('Raw').click()
    await check(result.raw_baseline)
    await button('Calibrated').click()
    await check(result.baseline)
    assert.equal(submissions, count)
    console.log(lookup[i], '500 baseline paths matched', await intervals.allTextContents())
    if (i === 2) {
      await page.locator('.controls select').nth(1).selectOption({label:'Next 10 team possessions'})
      await page.getByRole('slider', {name:/Pace/}).press('ArrowRight')
      const comparison = await next(() => page.getByRole('button', {name:/Run comparison/}).click())
      assert.deepEqual(comparison.baseline.margin_histogram, result.baseline.margin_histogram)
      assert.notDeepEqual(comparison.scenario.total_histogram, result.baseline.total_histogram)
      assert.ok(comparison.scenario.sampled_target_possessions <= 5000)
      await check(comparison.scenario)
      await button('Raw').click()
      await check(comparison.raw_scenario)
      await button('Calibrated').click()
      await check(comparison.scenario)
      for (const [width,height] of [[1366,768],[1280,720],[390,844]]) {
        await page.setViewportSize({width, height})
        const overflow = await page.evaluate(() => [...document.querySelectorAll('html,.forecast,.controls,.scorebar,.clock-box')].map(el => el.scrollWidth-el.clientWidth))
        assert.ok(overflow.every(value => value <= 1), JSON.stringify(overflow))
        if (width > 1000) {
          const clipped = await page.evaluate(() => [...document.querySelectorAll('.forecast,.controls')].map(el => el.scrollHeight-el.clientHeight))
          assert.ok(clipped.every(value => value <= 1), JSON.stringify(clipped))
        }
        await page.screenshot({path:join(output, 'checkpoint-' + width + '.png'),fullPage:true})
      }
      await page.setViewportSize({width:1366,height:768})
    }
  }
  assert.equal(submissions, 5)
  assert.deepEqual(errors, [])
  console.log('All checkpoints, recalibration, Q3 pace adjustment, responsive layout and Q4 reset verified')
} finally {
  await browser.close()
}
