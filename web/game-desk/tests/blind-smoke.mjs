// A disposable synthetic server is started by tests/run_blind_browser.py.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { join } from 'node:path'

const [url, output] = process.argv.slice(2)
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/blind$/)
const browser = await chromium.launch({
  headless: true, executablePath: process.env.EDGE_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
})
try {
  const page = await browser.newPage()
  const failures = []
  page.on('pageerror', err => failures.push(err.message))
  await page.goto(url)
  await page.locator('.blind-score').waitFor()
  const origin = new URL(url).origin
  const first = await (await page.request.get(origin + '/api/blind')).json()
  assert.equal(first.cohort, 'practice')
  assert.equal(first.card.case, 'F01')
  assert.doesNotMatch(JSON.stringify(first), /F02|game_id|final_score|actual/)
  await page.getByText(/Fictional games/).waitFor()
  for (const path of ['/api/game', '/cards.json', '/private.json', '/paths.npz', '/decisions.sqlite']) {
    assert.equal((await page.request.get(origin + path)).status(), 404)
  }
  const button = name => page.getByRole('button', { name, exact: true })
  for (const [width,height] of [[1366,768], [390,844]]) {
    await page.setViewportSize({width, height})
    const bounds = await page.locator('.blind').evaluate(el => ({
      x: el.scrollWidth - el.clientWidth, y: el.scrollHeight - el.clientHeight,
    }))
    assert.ok(bounds.x <= 1)
    if (width > 900) assert.ok(bounds.y <= 1, JSON.stringify(bounds))
    await page.screenshot({ path: join(output, 'fictional-' + width + '.png') })
  }
  assert.ok(await button('Review change').isDisabled())
  await button('Away').click()
  await page.getByRole('group', {name: 'Pace'}).getByText('1.2×').click()
  assert.ok(await button('Review change').isDisabled())
  await page.getByRole('textbox').fill('Second unit has been pushing the pace.')
  await button('Away').click()
  assert.ok(await button('Review change').isEnabled())
  await button('Review change').click()
  await page.getByRole('heading', {name: 'Adjust Away'}).waitFor()
  await button('Back').click()
  await button('Review change').click()
  await button('Lock decision').click()
  await page.getByText('Case F02').waitFor()
  const replay = { ticket: first.ticket, action: 'pass', team: null, weights: {}, reason: '' }
  const post = site => page.request.post(origin + '/api/blind', {data: replay, headers: {Origin: site}})
  assert.equal((await post('https://example.invalid')).status(), 403)
  assert.equal((await post(origin)).status(), 400)
  await page.reload()
  await page.getByText('Case F02').waitFor()
  assert.equal(await page.getByRole('textbox').inputValue(), '')
  for (const label of ['Case F03', 'Set complete']) {
    await button('Keep baseline').click()
    await button('Lock decision').click()
    await page.getByText(label).waitFor()
  }
  assert.equal(await page.locator('.blind-score').count(), 0)
  assert.deepEqual(failures, [])
  console.log('Desktop and mobile replay, restricted API, adjustment, reload, stale ticket and two passes verified')
} finally {
  await browser.close()
}
