import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

async function signIn(page: Page, role: 'employee' | 'administrator', workspace = 'Forge Works') {
  await page.goto('/')
  await page.getByLabel('Demo workspace').selectOption({ label: workspace })
  await page.getByRole('button', { name: `Demo ${role}` }).click()
  await expect(page.getByRole('heading', { name: 'Ask your documentation' })).toBeVisible()
}

test('administrator uploads and indexes a PDF, then verifies document permissions and deletion', async ({ page, browser, baseURL }) => {
  const marker = `Inspection threshold ${Date.now()}`
  const title = `Playwright ${marker}`
  await signIn(page, 'administrator', 'Harbor Works')
  await page.getByRole('button', { name: 'Document library', exact: true }).click()
  await page.getByRole('button', { name: 'Upload document' }).click()
  await page.getByLabel('PDF document').setInputFiles({ name: 'synthetic-inspection.pdf', mimeType: 'application/pdf', buffer: singlePagePdf(`${marker}: inspect the actuator every 19 days.`) })
  await page.getByLabel('Document title').fill(title)
  await page.getByLabel('Version', { exact: true }).fill('1.0')
  await page.getByLabel('Access', { exact: true }).selectOption('admin')
  const uploaded = page.waitForResponse((response) => response.url().endsWith('/api/documents') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Upload and index' }).click()
  const response = await uploaded
  expect(response.status()).toBe(201)
  const { id } = await response.json() as { id: string }
  const row = page.getByRole('row').filter({ hasText: title })
  try {
    await expect(row.getByText('Ready', { exact: true })).toBeVisible({ timeout: 120_000 })
    await row.getByRole('button', { name: new RegExp(title) }).first().click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(page.getByText('Version 1.0 · Page 1')).toBeVisible()
    await expect(page.getByText(`${marker}: inspect the actuator every 19 days.`)).toBeVisible()
    await page.getByRole('button', { name: 'Close dialog' }).click()

    await row.getByRole('button', { name: `Reindex ${title}` }).click()
    const reindex = page.waitForResponse((response) =>
      response.url().endsWith(`/api/documents/${id}/reindex`) && response.request().method() === 'POST'
    )
    await page.getByRole('button', { name: 'Queue reindex' }).click()
    const queued = await reindex
    expect(queued.status()).toBe(202)
    expect(await queued.json()).toMatchObject({ status: 'queued' })
    await expect.poll(async () => (await page.request.get(`/api/documents/${id}/pages/1`)).status(), {
      timeout: 120_000,
    }).toBe(200)
    await expect(row.getByText('Ready', { exact: true })).toBeVisible({ timeout: 120_000 })

    const disallowed = [
      { role: 'employee', workspace: 'Harbor Works' },
      { role: 'administrator', workspace: 'Forge Works' },
    ] as const
    for (const { role, workspace } of disallowed) {
      const context = await browser.newContext({ baseURL })
      try {
        const restrictedPage = await context.newPage()
        await signIn(restrictedPage, role, workspace)
        await restrictedPage.getByRole('button', { name: 'Document library', exact: true }).click()
        await expect(restrictedPage.getByRole('heading', { name: 'Document library' })).toBeVisible()
        if (role === 'employee') await expect(restrictedPage.getByRole('button', { name: 'Upload document' })).toHaveCount(0)
        await expect(restrictedPage.getByRole('row').filter({ hasText: title })).toHaveCount(0)
        expect((await restrictedPage.request.get(`/api/documents/${id}/pages/1`)).status()).toBe(404)
      } finally {
        await context.close()
      }
    }

    await row.getByRole('button', { name: `Delete ${title}` }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await page.getByRole('button', { name: 'Delete document', exact: true }).click()
    await expect(row).toHaveCount(0)
    expect((await page.request.get(`/api/documents/${id}/pages/1`)).status()).toBe(404)
  } finally {
    if ((await page.request.get(`/api/documents/${id}/pages/1`)).status() === 200 && baseURL) {
      await page.request.delete(`/api/documents/${id}`, { headers: { Origin: new URL(baseURL).origin } })
    }
  }
})

test('employee asks a maintenance question, opens a verified citation, and revisits the conversation', async ({ page }) => {
  await signIn(page, 'employee')
  await page.getByRole('button', { name: 'Maintenance recommendation' }).click()
  await page.getByRole('button', { name: 'Send question' }).click()
  const answer = page.locator('.message.assistant')
  await expect(answer.getByText(/intake (filter|cartridge)/i)).toBeVisible({ timeout: 140_000 })
  const citation = answer.getByRole('button').filter({ hasText: /manual.*p\. /i }).first()
  await expect(citation).toBeVisible({ timeout: 20_000 })
  await citation.click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: 'Extracted page text' })).toBeVisible()
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await answer.getByRole('button', { name: 'Helpful answer', exact: true }).click()
  await expect(answer.getByText('Feedback recorded')).toBeVisible()
  await page.getByRole('button', { name: 'New conversation' }).click()
  await page.getByRole('navigation', { name: 'Recent conversations' }).getByRole('button').filter({ hasText: 'What maintenance is recommended' }).first().click()
  await expect(page.getByRole('region', { name: 'Conversation' }).getByText(/intake (filter|cartridge)/i)).toBeVisible()
})

test('mobile navigation opens the equipment maintenance history', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, 'employee')
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('button', { name: 'Equipment register' }).click()
  await page.getByRole('button', { name: /M-204/ }).click()
  await expect(page.getByRole('heading', { name: 'Maintenance history' })).toBeVisible()
  await expect(page.getByText(/replaced the intake cartridge/i)).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('employee finds a document page through text search and compares two versions', async ({ page }) => {
  await signIn(page, 'employee')
  await page.getByRole('button', { name: 'Document library', exact: true }).click()
  await page.getByRole('button', { name: 'Search document text', exact: true }).click()
  await page.getByLabel('Text query').fill('standard filter inspection interval M-204')
  await page.getByLabel('Retrieval strategy').selectOption('bm25')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  const searchResults = page.getByRole('region', { name: 'Search results' })
  await searchResults.getByRole('button', { name: /Service Manual Version 2\.0 · Page 1/ }).click()
  await expect(page.getByRole('dialog').locator('.source-page')).toContainText('45 days')
  await page.getByRole('button', { name: 'Close dialog' }).click()

  await page.getByRole('button', { name: 'Compare versions' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Document', { exact: true }).selectOption({ label: 'Conveyor Transfer Module Service Manual' })
  await dialog.getByLabel('From version').selectOption({ label: '1.0 (archived)' })
  await dialog.getByLabel('To version').selectOption({ label: '2.0 (current)' })
  await dialog.getByRole('button', { name: 'Compare', exact: true }).click()
  await expect(dialog.getByRole('heading', { name: 'Conveyor Transfer Module Service Manual · 1.0 to 2.0' })).toBeVisible()
  const changes = dialog.getByLabel('Version changes')
  await expect(changes).toContainText('70 days')
  await expect(changes).toContainText('45 days')
})

test('employee downloads a structured maintenance report from the agent', async ({ page }) => {
  await signIn(page, 'employee')
  await page.getByRole('button', { name: 'Generate maintenance report' }).click()
  await page.getByRole('button', { name: 'Send question' }).click()
  await page.getByText('Structured maintenance report', { exact: true }).click({ timeout: 120_000 })
  await expect(page.getByRole('list', { name: 'Recorded services' })).toContainText('replaced the intake cartridge')
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download report JSON' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('maintenance-report-M-204.json')
  const report = JSON.parse(await readFile(await download.path(), 'utf8'))
  expect(report.equipment.code).toBe('M-204')
  expect(report.maintenance[0].serviced_on).toBe('2026-03-07')
  expect(report.documents.length).toBeGreaterThan(0)
})

function singlePagePdf(text: string) {
  const stream = `BT /F1 14 Tf 50 700 Td (${text}) Tj ET\n`
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}endstream`,
  ]
  const offsets = [0]
  let pdf = '%PDF-1.4\n'
  for (const [index, object] of objects.entries()) {
    offsets.push(Buffer.byteLength(pdf))
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`
  }
  const xref = Buffer.byteLength(pdf)
  pdf += `xref\n0 ${offsets.length}\n0000000000 65535 f \n`
  for (const offset of offsets.slice(1)) pdf += `${String(offset).padStart(10, '0')} 00000 n \n`
  pdf += `trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(pdf)
}
