import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-15T12:00:00Z'))
  // Stable fonts and no third-party requests in layout baselines.
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
  await page.route('https://fonts.gstatic.com/**', route => route.abort())
  await page.goto('/accounts/login/')
  await page.getByLabel('Username').fill('ui-review')
  await page.getByLabel('Password').fill('ui-review-only')
  await page.locator('form').getByRole('button').click()
  await expect(page).not.toHaveURL(/accounts\/login/)
})

test('header stays stable while React styles load', async ({ page }) => {
  for (const path of ['transcripts/', 'topics/', 'usage/', 'ingest/', 'youtube/']) {
    let release
    const ready = new Promise(resolve => { release = resolve })
    const hold = async route => { await ready; await route.continue() }
    await page.route('**/static/assets/*.css', hold)
    try {
      await page.goto(`/transcription/${path}`, { waitUntil: 'commit' })
      await page.locator('main').waitFor({ state: 'attached' })
      await expect(page.locator('header nav')).toHaveCSS('position', 'fixed')
      const measure = () => page.locator('header nav').evaluate(nav => {
        return [nav, ...nav.querySelectorAll('a, button, summary')].filter(el => el.getClientRects().length).map(el => {
          const r = el.getBoundingClientRect(), s = getComputedStyle(el)
          return { text: el.textContent.trim().slice(0, 30), x: r.x, y: r.y, width: r.width, height: r.height, font: s.font }
        })
      })
      const before = await measure()
      release()
      await page.waitForLoadState('networkidle')
      const after = await measure()
      expect(after.length).toBe(before.length)
      for (let i = 0; i < before.length; i++) {
        expect(after[i].font, `${path}: ${before[i].text}`).toBe(before[i].font)
        for (const dimension of ['x', 'y', 'width', 'height']) {
          expect(Math.abs(after[i][dimension] - before[i][dimension]), `${path}: ${before[i].text} ${dimension}`).toBeLessThanOrEqual(1)
        }
      }
    } finally { release(); await page.unroute('**/static/assets/*.css', hold) }
  }
})

test('header spans the viewport with the menu closed and open', async ({ page }, testInfo) => {
  for (const path of ['transcripts/', 'topics/', 'usage/', 'ingest/', 'youtube/']) {
    await page.goto(`/transcription/${path}`)
    await page.waitForLoadState('networkidle')
    await expect(page.locator('main h1')).toBeVisible()
    // Wait for the React bundles and their global styles, not just Django HTML.
    await expect(page.getByText('Loading usage…')).toHaveCount(0)
    await page.evaluate(() => document.fonts.ready)
    const checkEdges = async state => {
      const geometry = await page.locator('header > nav').evaluate(el => {
        const box = el.getBoundingClientRect()
        return { left: box.left, right: box.right, top: box.top,
          viewport: document.documentElement.clientWidth, innerWidth,
          scrollWidth: document.documentElement.scrollWidth }
      })
      console.log(`${testInfo.project.name} ${path} ${state}: ${JSON.stringify(geometry)}`)
      expect(Math.abs(geometry.left), `${path} ${state}: header left edge`).toBeLessThanOrEqual(1)
      expect(Math.abs(geometry.right - geometry.viewport), `${path} ${state}: header right edge`).toBeLessThanOrEqual(1)
      expect(Math.abs(geometry.top), `${path} ${state}: header top edge`).toBeLessThanOrEqual(1)
      expect(geometry.scrollWidth, `${path} ${state}: horizontal overflow`).toBeLessThanOrEqual(geometry.innerWidth)
    }
    await checkEdges('closed')
    if (testInfo.project.name === 'mobile') {
      await page.locator('header summary').click()
      await checkEdges('open')
      await page.locator('header summary').click()
    }
  }
})

test('shared page geometry and visual baselines', async ({ page }, testInfo) => {
  let reference
  for (const [path, title, name] of [
    ['transcripts/', 'List of Transcripts', 'transcripts'],
    ['topics/', 'Topics', 'topics'],
    ['usage/', 'Usage', 'usage'],
    ['ingest/', 'Ingest Artifact', 'ingest-file'],
    ['youtube/', 'Ingest Artifact', 'ingest-youtube'],
  ]) {
    await page.goto(`/transcription/${path}`)
    await page.waitForLoadState('networkidle')
    const heading = page.getByRole('heading', { name: title, exact: true, level: 1 })
    await expect(heading).toBeVisible()
    if (name === 'usage') await expect(page.getByText('Loading usage…')).toHaveCount(0)
    if (name === 'topics') await expect(page.locator('main li').filter({ hasText: 'Public meetings' }).first()).toBeVisible()
    const box = await heading.boundingBox()
    if (!reference) reference = box
    expect(Math.abs(box.x - reference.x)).toBeLessThanOrEqual(1)
    expect(Math.abs(box.y - reference.y)).toBeLessThanOrEqual(1)
    // Scrolling pages reserve scrollbar space in headed Chromium. Compare
    // against this page's content width, not a non-scrolling page's width.
    const content = await page.locator('main').boundingBox()
    const inset = await page.locator('main').evaluate(el => {
      const style = getComputedStyle(el)
      return { left: parseFloat(style.paddingLeft), right: parseFloat(style.paddingRight) }
    })
    expect(inset.left).toBeGreaterThanOrEqual(16)
    expect(inset.right).toBeGreaterThanOrEqual(16)
    expect(Math.abs(box.x - content.x - inset.left)).toBeLessThanOrEqual(1)
    expect(Math.abs(box.width - (content.width - inset.left - inset.right))).toBeLessThanOrEqual(1)
    const header = await page.locator('header').boundingBox()
    expect(box.y).toBeGreaterThanOrEqual(header.y + header.height)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    const menu = page.locator('header')
    if (testInfo.project.name === 'mobile') await menu.locator('summary').click()
    for (const label of ['Usage', 'Transcripts', 'Topics', 'Ingest Artifact']) {
      await expect(menu.getByRole('link', { name: label, exact: true }).filter({ visible: true })).toBeVisible()
    }
    const activeLabel = name.startsWith('ingest') ? 'Ingest Artifact' : name === 'transcripts' ? 'Transcripts' : title
    const activeLink = menu.locator('a[aria-current="page"]').filter({ visible: true })
    await expect(activeLink).toHaveCount(1)
    await expect(activeLink).toHaveText(activeLabel)
    const inactiveLink = menu.getByRole('link', { name: activeLabel === 'Usage' ? 'Topics' : 'Usage', exact: true }).filter({ visible: true })
    await inactiveLink.hover()
    expect(await inactiveLink.evaluate(el => getComputedStyle(el).backgroundColor)).toBe('rgba(0, 0, 0, 0)')
    expect(await activeLink.evaluate(el => getComputedStyle(el).textDecorationLine)).toBe('none')
    expect(await activeLink.evaluate(el => getComputedStyle(el).backgroundColor)).toBe('rgb(212, 175, 55)')
    expect(await activeLink.evaluate(el => getComputedStyle(el).color)).toBe('rgb(255, 255, 255)')
    if (activeLabel === 'Ingest Artifact') {
      const selected = await activeLink.boundingBox()
      const logout = await menu.getByRole('button', { name: 'Log Out' }).filter({ visible: true }).boundingBox()
      expect(testInfo.project.name === 'mobile' ? logout.y - (selected.y + selected.height) : logout.x - (selected.x + selected.width)).toBeGreaterThanOrEqual(4)
    }
    await expect(activeLink).toHaveAttribute('aria-current', 'page')
    if (testInfo.project.name === 'mobile') await menu.locator('summary').click()
    await page.mouse.move(0, page.viewportSize().height - 1)
    if (name.startsWith('ingest')) {
      const source = await page.getByRole('navigation', { name: 'Artifact source' }).boundingBox()
      expect(source.y).toBeGreaterThan(box.y + box.height)
    }
    await expect(page).toHaveScreenshot(`${name}.png`, { fullPage: true })
  }
})

test('source switching and validation keep the page shell usable', async ({ page }, testInfo) => {
  await page.goto('/transcription/ingest/')
  await expect(page.locator('input[type=file]')).toBeVisible()
  await page.getByRole('link', { name: 'YouTube URL', exact: true }).click()
  await expect(page.getByLabel('YouTube video URL')).toBeVisible()
  await expect(page.locator('.artifact-source-switch a[aria-current="page"]')).toHaveText('YouTube URL')
  await expect(page.locator('.artifact-source-panel form')).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('youtube-tabs.png'), fullPage: true })
  await page.getByLabel('YouTube video URL').fill('https://example.com/watch?v=invalid')
  await page.getByLabel('I am authorized').check()
  await page.getByRole('button', { name: 'Create transcript', exact: true }).click()
  await expect(page.locator('.errorlist')).toBeVisible()
  await page.getByRole('link', { name: 'Upload a file', exact: true }).click()
  await expect(page.locator('input[type=file]')).toBeVisible()
  await expect(page.locator('.artifact-source-switch a[aria-current="page"]')).toHaveText('Upload a file')
  await page.screenshot({ path: testInfo.outputPath('file-tabs.png'), fullPage: true })
  await page.getByRole('button', { name: 'Upload', exact: true }).click()
  expect(await page.locator('input[type=file]').evaluate(el => el.validity.valueMissing)).toBeTruthy()
})
