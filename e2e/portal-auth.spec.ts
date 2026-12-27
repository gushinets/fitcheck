import { expect, test } from "@playwright/test"
import { portalSignIn } from "./portal"

test("clears the callback fragment and establishes an opaque local session", async ({ page }) => {
  await page.goto("/")
  await portalSignIn(page, "callback-acceptance")
  const session = await page.request.get("/api/backend/v1/auth/session")
  expect(session.ok()).toBe(true)
  expect(Object.keys(await session.json()).sort()).toEqual(["csrfToken", "user"])
  const cookie = (await page.context().cookies()).find(item => item.name === "fitcheck_session")
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Lax", path: "/" })
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain(cookie!.value)
  await page.getByRole("button", { name: "Sign out", exact: true }).click()
  expect((await page.request.get("/api/backend/v1/auth/session")).status()).toBe(401)
})

test("an invalid callback never starts a guest session", async ({ page }) => {
  await page.goto("/auth/portal/callback#code=invalid&state=invalid")
  await expect(page.getByText("Sign-in could not be completed", { exact: false })).toBeVisible()
  expect(new URL(page.url()).hash).toBe("")
  expect((await page.context().cookies()).some(cookie => cookie.name === "fitcheck_guest")).toBe(false)
})

test("login-first hides the demo and independently denies guest access", async ({ page, browser }) => {
  const change = (enabled: boolean) => page.request.post(`http://127.0.0.1:38154/testing/guest-mode?enabled=${enabled}`)
  expect((await change(false)).ok()).toBe(true)
  try {
    await page.goto("/")
    await expect(page.getByRole("button", { name: "Continue with Payment Portal" })).toBeVisible()
    await expect(page.getByRole("button", { name: "Try without an account" })).toHaveCount(0)
    expect((await page.request.get("/api/backend/v1/quota?mode=guest")).status()).toBe(403)
    await page.getByRole("button", { name: "RU", exact: true }).click()
    await portalSignIn(page, "login-first-acceptance")
    const first = await page.request.get("/api/backend/v1/auth/session")
    expect(first.ok()).toBe(true)
    const account = (await first.json()).user.id
    expect((await (await page.request.get("/api/backend/v1/preferences")).json()).locale).toBe("ru")
    await page.getByRole("button", { name: "Выйти", exact: true }).click()
    await expect.poll(async () => (await page.request.get("/api/backend/v1/auth/session")).status()).toBe(401)
    const returning = await browser.newContext({ locale: "en-US", baseURL: "http://127.0.0.1:38153" })
    try {
      const secondPage = await returning.newPage()
      await secondPage.goto("/")
      await portalSignIn(secondPage, "login-first-acceptance")
      expect((await (await secondPage.request.get("/api/backend/v1/auth/session")).json()).user.id).toBe(account)
      expect((await (await secondPage.request.get("/api/backend/v1/preferences")).json()).locale).toBe("ru")
    } finally { await returning.close() }
  } finally {
    await change(true)
  }
})

test("failed logout hides private screens and can be retried", async ({ page }) => {
  await page.goto("/")
  await portalSignIn(page, "logout-retry-acceptance")
  const logout = "**/api/backend/v1/auth/logout"
  await page.route(logout, route => route.abort(), { times: 1 })
  await page.getByRole("button", { name: "Sign out", exact: true }).click()
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible()
  await expect(page.getByRole("button", { name: "Continue with Payment Portal" })).toHaveCount(0)
  expect((await page.request.get("/api/backend/v1/auth/session")).ok()).toBe(true)
  let protectedSessionReads = 0
  await page.route("**/api/backend/v1/auth/session", route => {
    protectedSessionReads++
    return route.fulfill({ status: 503, json: { error: { code: "service_unavailable", message: "Unavailable", details: [] } } })
  })
  await page.reload()
  await expect(page.getByRole("main").getByRole("button", { name: "Sign out", exact: true })).toBeVisible()
  await expect(page.getByRole("button", { name: "Continue with Payment Portal" })).toHaveCount(0)
  await page.getByRole("button", { name: "Sign out", exact: true }).click()
  expect(protectedSessionReads).toBe(0)
  await expect.poll(async () => (await page.request.get("/api/backend/v1/auth/session")).status()).toBe(401)
})
