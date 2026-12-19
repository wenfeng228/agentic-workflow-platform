import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const baseURL = 'http://127.0.0.1:18143'
export default defineConfig({
  testDir: './e2e', workers: 1, timeout: 60000, expect: { timeout: 30000 },
  use: { baseURL, viewport: { width: 1360, height: 860 },
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } },
  webServer: {
    command: 'bash ../scripts/local.sh serve', url: `${baseURL}/health/`,
    env: { PORT: '18143', RELAY_STATE: mkdtempSync(join(tmpdir(), 'relay-')), RELAY_BEDROCK: 'off',
      RELAY_STORAGE: 'embedded' },
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10000 },
  },
})
