import process from 'node:process'
import { test, expect } from '@playwright/test'
import { login, submit, finished, usage, charge } from './helpers.js'

// One explicitly authorized public video, no retries or extra paid submissions.
test('live public video goes through the broker, worker, transcript and ledger', async ({ page }) => {
  const id = process.env.BILLING_VIDEO_ID
  expect(id, 'Set BILLING_VIDEO_ID to an authorized public English video').toMatch(/^[\w-]{11}$/)
  await login(page, 'live')
  const url = await submit(page, id)
  await finished(page, false, 2000000)
  const header = page.locator('.transcript-header')
  await expect(header).toContainText(/English captions|AI transcription via Supadata/)
  const fromSupadata = (await header.innerText()).includes('Supadata')
  expect(await submit(page, id)).toBe(url)
  if (!fromSupadata) {
    await usage(page, 'live', 0)
    await expect(page.getByText('No usage events match this selection.')).toBeVisible()
    console.log('Free direct captions delivered. Supadata was not exercised.')
    return
  }
  await page.goto('/transcription/usage/')
  const row = page.getByRole('row').filter({ has: page.locator('summary') })
  await expect(row).toHaveCount(1)
  await expect(row).toContainText('supadata-youtube')
  if (await row.getByText('reconciliation required', { exact: true }).count()) {
    await charge(row, 'reconciliation required', 'Not finalized')
    await expect(page.locator('.usage-cards')).toContainText('0 completed events')
    console.log('Supadata delivered. Final credits require dashboard confirmation.')
    return
  }
  await row.locator('summary').click()
  const credits = Number(await row.getByText('Supadata credits', { exact: true }).locator('+ dd').innerText())
  expect(credits).toBeGreaterThan(0)
  const money = value => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 10 }).format(value)
  await expect(row.getByRole('cell').nth(3)).toHaveText('succeeded')
  await expect(row.getByRole('cell').nth(4)).toHaveText(money(credits * 0.0056666667 * 4))
  await expect(page.locator('.usage-cards')).toContainText('1 completed events')
  console.log('Supadata confirmed credits', credits)
})
