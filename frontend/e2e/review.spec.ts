import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

test('review survives refresh and publishes runnable sources', async ({ page }, info) => {
  await page.goto('/')
  await page.getByRole('button', { name: '运行示例' }).click()
  await expect(page.getByText('4/4 测试通过')).toHaveCount(2)
  await page.reload()
  await expect(page.getByText(/Math.round/)).toBeVisible()
  await expect(page.getByText(/>= 5000/)).toBeVisible()
  await expect(page.getByText('下载源码')).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('review.png') })
  await page.getByRole('button', { name: '批准并发布' }).click()
  const download = page.waitForEvent('download')
  await page.getByText('下载源码').click()
  const path = await (await download).path()
  const target = info.outputPath('source')
  execFileSync('unzip', ['-q', path, '-d', target])
  expect(execFileSync('../backend/.venv/bin/python', [join(target, 'verify.py'), '--bundle'], { encoding: 'utf8' })).toContain('All cases passed')
  await page.getByText('运行详情').click()
  await expect(page.getByText(/发布摘要/)).toBeVisible()
})

test('reject leaves no archive on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByText('运行示例').click()
  await page.getByRole('button', { name: '拒绝' }).click()
  await expect(page.locator('main').getByText('已拒绝', { exact: true })).toBeVisible()
  await expect(page.getByText('下载源码')).toHaveCount(0)
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390)
})
