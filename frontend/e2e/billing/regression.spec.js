import { Buffer } from 'node:buffer'
import { test, expect } from '@playwright/test'
import { login, submit, finished, usage, charge, control } from './helpers.js'

test('direct English captions are free', async ({ page }) => {
  await login(page, 'free')
  await submit(page, 'free0000001')
  await finished(page)
  await expect(page.getByText('Free public captions')).toBeVisible()
  await expect(page.locator('.transcript-header')).toContainText('Creator-provided English captions')
  await usage(page, 'free', 0)
  await expect(page.getByText('No usage events match this selection.')).toBeVisible()
})

test('blocked metadata uses fallback, then deduplicates a delivered video', async ({ page }) => {
  await login(page, 'blocked')
  const url = await submit(page, 'blocked0001')
  await finished(page)
  await expect(page.locator('.transcript-header')).toContainText('English captions via Supadata')
  await expect(page.getByText('Supadata hearing blocked0001')).toBeVisible()
  expect(await submit(page, 'blocked0001')).toBe(url)
  await charge(await usage(page, 'blocked', 1), 'succeeded', '$0.0226666668', '$0.0056666667', 1)
})

test('failed direct track falls back to generated transcription at four credits', async ({ page }) => {
  await login(page, 'generated')
  await submit(page, 'generated01')
  await finished(page)
  await expect(page.locator('.transcript-header')).toContainText('AI transcription via Supadata')
  await charge(await usage(page, 'generated', 1), 'succeeded', '$0.0906666672', '$0.0226666668', 4)
})

test('provider success alone cannot charge before the transcript is saved', async ({ page }) => {
  await login(page, 'pending')
  const url = await submit(page, 'pending0001')
  await expect(page.getByText('Transcription in progress...')).toBeVisible()
  await expect(page.getByText(/Checking for English captions/)).toBeVisible()
  const report = await page.context().newPage()
  try {
    expect(await submit(report, 'pending0001')).toBe(url)
    await charge(await usage(report, 'pending', 0), 'awaiting delivery', 'Not finalized', '$0.0056666667', 1)
  } finally {
    // Notifications are deduplicated across tabs via localStorage.
    await report.close()
    await control(page, 'release')
  }
  await finished(page)
  await expect(page.getByText('Supadata hearing pending0001')).toBeVisible()
  await charge(await usage(page, 'pending', 1), 'succeeded', '$0.0226666668', '$0.0056666667', 1)
})

for (const user of ['failed', 'rejected']) {
  test(user === 'failed' ? 'failed persistence retains provider cost only' : 'provider rejection costs customer zero', async ({ page }) => {
    await login(page, user)
    await submit(page, user.padEnd(11, '0'))
    await finished(page, true)
    await expect(page.getByRole('button', { name: 'Retry video processing' })).toBeVisible()
    const row = await usage(page, user, 0)
    if (user === 'failed') await charge(row, 'not billable', '$0.00', '$0.0056666667', 1)
    else await charge(row, 'failed', '$0.00')
  })
}

test('async estimate waits for final credits after delivery', async ({ page }) => {
  await login(page, 'async')
  await submit(page, 'async000001')
  await finished(page)
  await expect(page.getByText('Asynchronous hearing')).toBeVisible()
  await charge(await usage(page, 'async', 0), 'reconciliation required', 'Not finalized', null, '4 estimated')
  await control(page, 'confirm')
  await charge(await usage(page, 'async', 1), 'succeeded', '$0.1360000008', '$0.0340000002', 6)
})

test('uploaded WAV follows duration billing without Supadata', async ({ page }) => {
  await login(page, 'file')
  await page.goto('/transcription/ingest/')
  await page.locator('[name=name]').fill('One second upload')
  // One second of silence, PCM mono 16 kHz. FFmpeg processes this actual file.
  const buffer = Buffer.alloc(32044)
  buffer.write('RIFF'); buffer.writeUInt32LE(32036, 4); buffer.write('WAVEfmt ', 8)
  buffer.writeUInt32LE(16, 16); buffer.writeUInt16LE(1, 20); buffer.writeUInt16LE(1, 22)
  buffer.writeUInt32LE(16000, 24); buffer.writeUInt32LE(32000, 28)
  buffer.writeUInt16LE(2, 32); buffer.writeUInt16LE(16, 34)
  buffer.write('data', 36); buffer.writeUInt32LE(32000, 40)
  await page.locator('input[type=file]').setInputFiles({ name: 'fixture.wav', mimeType: 'audio/wav', buffer })
  await page.getByRole('button', { name: 'Upload', exact: true }).click()
  await finished(page)
  await expect(page.getByText('Uploaded file transcript')).toBeVisible()
  const row = await usage(page, 'file', 1)
  await charge(row, 'succeeded', '$0.0003', '$0.000075')
  await expect(row).toContainText('gpt-transcribe')
  await expect(row).toContainText('Audio seconds')
})

test('pricing preview and confirmation change future charges only', async ({ page }) => {
  await login(page, 'pricing')
  await submit(page, 'pricing0001')
  await finished(page)
  await usage(page, 'pricing', 1)
  await page.getByRole('button', { name: 'Pricing Administration' }).click()
  const form = page.locator('.pricing-management form')
  await form.getByLabel('Record type').selectOption('task')
  await form.getByLabel('Immediate activation').check()
  await form.getByRole('combobox', { name: 'Model', exact: true }).selectOption('supadata-youtube')
  await form.getByLabel('Multiplier', { exact: true }).fill('2')
  await form.getByText('Preview change').click()
  await expect(form.locator('.pricing-preview')).toContainText('$0.0113333334/credit')
  await form.getByLabel(/I confirm/).check()
  await form.getByText('Confirm and save pricing').click()
  await expect(page.getByText(/Saved task pricing/)).toBeVisible()
  await submit(page, 'pricing0002')
  await finished(page)
  const rows = await usage(page, 'pricing', 2)
  await expect(rows).toHaveCount(2)
  await charge(rows.first(), 'succeeded', '$0.0113333334', '$0.0056666667', 1)
  await charge(rows.last(), 'succeeded', '$0.0226666668', '$0.0056666667', 1)
})
