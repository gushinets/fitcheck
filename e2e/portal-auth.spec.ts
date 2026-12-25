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

test("login-first hides the demo and independently denies guest access", async ({ page }) => {
  const change = (enabled: boolean) => page.request.post(`http://127.0.0.1:38154/testing/guest-mode?enabled=${enabled}`)
  expect((await change(false)).ok()).toBe(true)
  try {
    await page.goto("/")
    await expect(page.getByRole("button", { name: "Continue with Payment Portal" })).toBeVisible()
    await expect(page.getByRole("button", { name: "Try without an account" })).toHaveCount(0)
    expect((await page.request.get("/api/backend/v1/quota?mode=guest")).status()).toBe(403)
    await portalSignIn(page, "login-first-acceptance")
    expect((await page.request.get("/api/backend/v1/auth/session")).ok()).toBe(true)
  } finally {
    await change(true)
  }
})
