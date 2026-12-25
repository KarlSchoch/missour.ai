import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  testIgnore: '**/billing/**',
  workers: 1,
  timeout: 60000,
  expect: { timeout: 15000, toHaveScreenshot: { animations: 'disabled', maxDiffPixelRatio: 0.002 } },
  use: {
    baseURL: 'http://127.0.0.1:8765', browserName: 'chromium', trace: 'retain-on-failure',
    // Match headed Chromium's native-control rounding to headless on scaled Windows displays.
    launchOptions: { args: ['--force-device-scale-factor=1', '--high-dpi-support=1'] },
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 1000 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 } } },
  ],
  webServer: {
    command: 'npm run build && poetry run python ../scripts/ui-test-server.py',
    url: 'http://127.0.0.1:8765/accounts/login/',
    reuseExistingServer: false,
    timeout: 180000,
  },
})
