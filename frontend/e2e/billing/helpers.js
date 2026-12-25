import { expect } from '@playwright/test'

export async function login(page, user) {
  await page.route(/^https:\/\/fonts\./, route => route.abort())
  await page.goto('/accounts/login/')
  await page.getByLabel('Username').fill(user)
  await page.getByLabel('Password').fill('billing-fixture')
  await page.locator('form').getByRole('button').click()
  await expect(page).not.toHaveURL(/accounts\/login/)
}

export async function submit(page, id) {
  expect(id).toMatch(/^[\w-]{11}$/)
  await page.goto('/transcription/youtube/')
  await page.getByLabel('YouTube video URL').fill('https://www.youtube.com/watch?v=' + id)
  await page.getByLabel('I am authorized').check()
  await page.getByRole('button', { name: 'Create transcript' }).click()
  await expect(page).toHaveURL(/\/transcription\/transcripts\/\d+\/$/)
  return page.url()
}

export async function finished(page, failure = false, timeout = 30000) {
  const message = page.getByText(/^Background job (complete|failed)$/).first()
  await expect(message).toBeVisible({ timeout })
  await expect(message).toHaveText(failure ? 'Background job failed' : 'Background job complete')
  await page.reload()
  if (failure) await expect(page.getByText(/No transcription charge applies/)).toBeVisible()
  else await expect(page.getByText('Trancript Text', { exact: true }).locator('+ p')).toHaveText(/\S/)
}

export async function usage(page, user, count) {
  await page.goto('/transcription/usage/')
  const select = page.locator('.usage-filters').getByLabel('User')
  if (!['free', 'live'].includes(user)) await select.selectOption({ label: user }, { timeout: 15000 })
  await expect(page.locator('.usage-cards')).toContainText(count + ' completed events')
  return page.getByRole('row').filter({ has: page.locator('summary') })
}

export async function charge(row, status, billed, base, credits) {
  await expect(row).toHaveCount(1)
  await expect(row.getByRole('cell').nth(3)).toHaveText(status)
  await expect(row.getByRole('cell').nth(4)).toHaveText(billed)
  await row.locator('summary').click()
  if (credits !== undefined) {
    await expect(row).toContainText('supadata-youtube')
    await expect(row.getByText('Supadata credits', { exact: true }).locator('+ dd')).toHaveText(String(credits))
  }
  if (base) await expect(row.getByText('Base cost', { exact: true }).locator('+ dd')).toHaveText(base)
}

export async function control(page, action) {
  const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'csrftoken')
  const response = await page.request.post('/billing-fixture/' + action + '/', {
    headers: { 'X-CSRFToken': csrf.value },
  })
  expect(response.ok()).toBeTruthy()
}
