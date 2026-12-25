import process from 'node:process'
import { defineConfig } from '@playwright/test'

const docker = process.env.BILLING_DOCKER === '1'
const live = process.env.BILLING_LIVE === '1'
if (live && !docker) throw new Error('Use the isolated Compose project for live billing tests')
const baseURL = docker ? 'http://billing-app:8766' : 'http://127.0.0.1:8766'

export default defineConfig({
  testDir: './e2e/billing',
  testMatch: live ? 'live.spec.js' : 'regression.spec.js',
  workers: 1,
  retries: 0,
  timeout: live ? 2100000 : 90000,
  expect: { timeout: 20000 },
  reporter: 'list',
  use: { baseURL, browserName: 'chromium', locale: 'en-US', actionTimeout: 20000, trace: live ? 'off' : 'retain-on-failure' },
  webServer: docker ? undefined : {
    command: 'npm run build && poetry run python ../scripts/billing-test-server.py',
    url: baseURL + '/accounts/login/',
    timeout: 180000,
    reuseExistingServer: false,
  },
})
