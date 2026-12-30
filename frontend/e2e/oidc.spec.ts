import { randomBytes } from 'node:crypto'
import { expect, test } from '@playwright/test'

test('local Keycloak registration provisions an employee through the OIDC callback', async ({ page, baseURL }) => {
  const config = await page.request.get('/api/config')
  expect(config.ok()).toBe(true)
  test.skip(!(await config.json()).oidc_enabled, 'This stack has no OIDC issuer configured.')
  const provider = new URL(process.env.PLAYWRIGHT_LOCAL_OIDC_ISSUER ?? 'http://localhost:8180/realms/knowledge')
  const authorize = await page.request.get('/api/auth/login', { maxRedirects: 0 })
  expect(authorize.status()).toBe(302)
  const redirect = new URL(authorize.headers().location ?? '')
  expect(redirect.origin).toBe(provider.origin)
  expect(redirect.pathname).toBe(`${provider.pathname}/protocol/openid-connect/auth`)
  expect(redirect.searchParams.get('code_challenge_method')).toBe('S256')
  expect(redirect.searchParams.get('state')).toBeTruthy()

  await page.goto('/')
  await page.getByRole('link', { name: 'Sign in with OpenID Connect' }).click()
  await page.getByRole('link', { name: 'Register', exact: true }).click()
  const suffix = randomBytes(8).toString('hex')
  const password = `Synthetic-employee-${randomBytes(18).toString('hex')}`
  await page.locator('#firstName').fill('Verification')
  await page.locator('#lastName').fill('Employee')
  await page.locator('#email').fill(`verification-${suffix}@example.invalid`)
  await page.locator('#username').fill(`fieldwork-verification-${suffix}`)
  await page.locator('#password').fill(password)
  await page.locator('#password-confirm').fill(password)
  await page.getByRole('button', { name: 'Register', exact: true }).click()
  await page.waitForURL(new URL('/', baseURL).toString())
  await expect(page.getByRole('heading', { name: 'Ask your documentation' })).toBeVisible()

  const profile = await page.request.get('/api/me')
  expect(profile.ok()).toBe(true)
  expect(await profile.json()).toMatchObject({ tenant: 'foundry', role: 'employee' })
  expect((await page.request.get('/api/admin/stats')).status()).toBe(403)

  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()
  expect((await page.request.get('/api/me')).status()).toBe(401)
})
