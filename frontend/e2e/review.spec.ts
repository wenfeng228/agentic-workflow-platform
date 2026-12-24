import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

test('review survives refresh and publishes runnable sources', async ({ page }, info) => {
  await page.goto('/login/')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.getByRole('heading', { name: 'Review a rule change' })).toBeVisible()
  await expect(page.locator('body')).not.toContainText(/\p{Script=Han}/u)
  await page.getByRole('button', { name: 'Run example' }).click()
  await expect(page.getByText('4/4 tests passed')).toHaveCount(2)
  await expect(
    page.getByRole('heading', {
      name: 'Free shipping on orders of $50 or more; round a 10% discount to the nearest cent.',
    }),
  ).toBeVisible()
  await expect(page.locator('body')).not.toContainText(/\p{Script=Han}/u)
  await page.reload()
  await expect(page.getByText(/Math.round/)).toBeVisible()
  await expect(page.getByText(/>= 5000/)).toBeVisible()
  await expect(page.getByText('Download source')).toHaveCount(0)
  await page.getByText('Test cases for shipping.js').click()
  await expect(page.getByRole('row').filter({ hasText: '5000' }).getByRole('cell')).toHaveText([
    '5000',
    '0',
  ])
  await page.mouse.move(0, 0)
  await page.locator('main').screenshot({ path: info.outputPath('approval.png') })
  await page.screenshot({ path: info.outputPath('review.png') })
  await page.getByRole('button', { name: 'Approve and publish' }).click()
  const download = page.waitForEvent('download')
  await page.getByText('Download source').click()
  const path = await (await download).path()
  const target = info.outputPath('source')
  execFileSync('unzip', ['-q', path, '-d', target])
  expect(
    execFileSync('../backend/.venv/bin/python', [join(target, 'verify.py'), '--bundle'], {
      encoding: 'utf8',
    }),
  ).toContain('All cases passed')
  await page.getByText('Run details').click()
  const receipt = await page
    .getByText(/Publication SHA-256/)
    .locator('code')
    .innerText()
  expect(receipt).toMatch(/^[a-f0-9]{64}$/)
  const checked = execFileSync(
    '../backend/.venv/bin/python',
    ['../backend/workflow/sandbox.py', '--check', target, receipt],
    { encoding: 'utf8' },
  )
  expect(checked).toContain('Receipt matched')
})

test('reject leaves no archive on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390)
  await page.getByText('Run example').click()
  await page.getByRole('button', { name: 'Reject' }).click()
  await expect(page.locator('main').getByText('Rejected', { exact: true })).toBeVisible()
  await expect(page.locator('body')).not.toContainText(/\p{Script=Han}/u)
  await expect(page.getByText('Download source')).toHaveCount(0)
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390)
})

test('inspect a submission locally and export the approved change', async ({ page }, info) => {
  await page.goto('/')
  const file = page.getByLabel('Review file (JSON)')
  const upload = (payload: unknown) =>
    file.setInputFiles({
      name: 'review.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(payload)),
    })
  await upload({})
  await expect(page.getByRole('alert')).toContainText('pack.py')
  const content = 'function calculate(cents) {\n  return Math.floor(cents / 100);\n}\n'
  const change = {
    goal: 'Round loyalty points to the nearest dollar',
    base_commit: 'a'.repeat(40),
    project: {
      name: 'loyalty',
      files: [
        {
          path: 'points.js',
          content,
          cases: [
            [49, 0],
            [50, 1],
            [151, 2],
          ],
        },
      ],
    },
    proposals: { 'points.js': content.replace('floor', 'round') },
  }
  await upload(change)
  await expect(page.getByText('3 cases')).toBeVisible()
  await page.getByRole('button', { name: 'Verify changes' }).click()
  await expect(page.getByText('3/3 tests passed')).toBeVisible()
  await expect(page.getByText('Download patch')).toHaveCount(0)
  await page.getByRole('button', { name: 'Approve and publish' }).click()
  const download = page.waitForEvent('download')
  await page.getByText('Download patch').click()
  const patch = await download
  expect(patch.suggestedFilename()).toMatch(/^relay-.*\.patch$/)
  await patch.saveAs(info.outputPath('points.patch'))
  await page.getByText('New run').click()
  await upload({ ...change, proposals: { 'points.js': content.replace('floor', 'ceil') } })
  await page.getByRole('button', { name: 'Verify changes' }).click()
  await expect(page.getByText(/First failing input/)).toContainText('49')
  await expect(page.getByText('Download patch')).toHaveCount(0)
})
