import { createHash } from "node:crypto"
import { expect, test } from "@playwright/test"
import { portalSignIn } from "./portal"

test("clears the callback fragment and establishes an opaque local session", async ({ page }) => {
  await page.goto("/")
  await portalSignIn(page, "callback-acceptance")
  const session = await page.request.get("/api/backend/v1/auth/session")
  expect(session.ok()).toBe(true)
  expect(Object.keys(await session.json()).sort()).toEqual(["csrfToken", "user"])
  const cookie = (await page.context().cookies()).find(item => /^fitcheck_session_[0-9a-f]{32}$/.test(item.name))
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


test("a delayed logout response preserves a newer sign-in in another tab", async ({ page, context }) => {
  await page.goto("/")
  await portalSignIn(page, "delayed-logout-old-account")
  const sessionUrl = "/api/backend/v1/auth/session"
  const first = await page.request.get(sessionUrl)
  expect(first.ok()).toBe(true)
  const { user: { id: oldUser }, csrfToken } = await first.json()
  // Keep the initiating tab on a same-origin document without the app's
  // cross-tab reload, so Chromium receives the delayed HTTP response.
  await page.goto("/api/backend/v1/auth/config")

  let reportCommit!: (status: number) => void
  const committed = new Promise<number>(resolve => { reportCommit = resolve })
  let releaseLogout!: () => void
  const release = new Promise<void>(resolve => { releaseLogout = resolve })
  await page.route("**/api/backend/v1/auth/logout", async route => {
    const response = await route.fetch()
    reportCommit(response.status())
    await release
    const cookie = response.headers()["set-cookie"]
    await route.fulfill({ status: response.status(), headers: cookie ? { "set-cookie": cookie } : {} })
  })
  const other = await context.newPage()
  const logoutResponse = page.evaluate(async proof => (await fetch("/api/backend/v1/auth/logout", {
    method: "POST", headers: { "X-CSRF-Token": proof },
  })).status, csrfToken)
  try {
    expect(await committed).toBe(204)
    expect((await other.request.get(sessionUrl)).status()).toBe(401)
    await other.goto("/")
    await portalSignIn(other, "delayed-logout-new-account")
    const second = await other.request.get(sessionUrl)
    expect(second.ok()).toBe(true)
    const newUser = (await second.json()).user.id
    expect(newUser).not.toBe(oldUser)

    releaseLogout()
    expect(await logoutResponse).toBe(204)
    const retained = await other.request.get(sessionUrl)
    expect(retained.ok()).toBe(true)
    expect((await retained.json()).user.id).toBe(newUser)
  } finally {
    releaseLogout()
    await other.close()
  }
})


test("a delayed successful exchange preserves the newer account", async ({ page, context }) => {
  await page.goto("/")
  let reportCommit!: (status: number) => void
  const committed = new Promise<number>(resolve => { reportCommit = resolve })
  let releaseExchange!: () => void
  const release = new Promise<void>(resolve => { releaseExchange = resolve })
  await page.route("**/api/backend/v1/auth/portal/exchange", async route => {
    const response = await route.fetch()
    reportCommit(response.status())
    await release
    await route.fulfill({ response })
  })

  const first = portalSignIn(page, "delayed-exchange-old-account")
  const other = await context.newPage()
  const sessionUrl = "/api/backend/v1/auth/session"
  try {
    expect(await committed).toBe(200)
    // Keep this tab on the entry page even if route.fetch shared the old cookie.
    await other.route("**/api/backend/v1/auth/session", route => route.fulfill({
      status: 401, json: { error: { code: "unauthenticated", message: "Sign in", details: [] } },
    }), { times: 1 })
    await other.goto("/")
    await portalSignIn(other, "delayed-exchange-new-account")
    const second = await other.request.get(sessionUrl)
    expect(second.ok()).toBe(true)
    const current = (await second.json()).user.id
    releaseExchange()
    await first
    const retained = await other.request.get(sessionUrl)
    expect(retained.ok()).toBe(true)
    expect((await retained.json()).user.id).toBe(current)
  } finally {
    releaseExchange()
    await first.catch(() => {})
    await other.close()
  }
})


test("initial Portal outage still allows local sign-out", async ({ page }) => {
  await page.goto("/")
  await portalSignIn(page, "initial-outage-logout")
  const session = await page.request.get("/api/backend/v1/auth/session")
  const { csrfToken, user } = await session.json()
  const accountKey = "fitcheck.pending-analysis." + user.id
  const guestKey = "fitcheck.pending-analysis.guest"
  await page.evaluate(({ accountKey, guestKey }) => {
    localStorage.setItem(accountKey, "account receipt")
    localStorage.setItem(guestKey, "guest receipt")
  }, { accountKey, guestKey })
  const digest = createHash("sha256").update(csrfToken).digest("hex")
  await page.route("**/api/backend/v1/auth/session", route => route.fulfill({
    status: 503, json: { error: { code: "service_unavailable", message: "Unavailable", details: [{ code: "logout_session_digest", location: [digest, user.id] }] } },
  }))
  await page.reload()
  const signOut = page.getByRole("button", { name: "Sign out", exact: true })
  await expect(signOut).toBeVisible()
  await signOut.click()
  await expect.poll(async () => (await page.request.get("/api/backend/v1/auth/session")).status()).toBe(401)
  await expect(signOut).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Try without an account" })).toBeVisible()
  const receipts = await page.evaluate(({ accountKey, guestKey }) =>
    [localStorage.getItem(accountKey), localStorage.getItem(guestKey)], { accountKey, guestKey })
  expect(receipts).toEqual([null, "guest receipt"])
})


test("a delayed first start leaves the newer callback authenticated", async ({ page, context, playwright }) => {
  const other = await context.newPage()
  const transport = await playwright.request.newContext()
  let releaseStart!: () => void
  const startDelay = new Promise<void>(resolve => { releaseStart = resolve })
  let signalStart!: (status: number) => void
  const startCommitted = new Promise<number>(resolve => { signalStart = resolve })
  let releaseExchange!: () => void
  const exchangeDelay = new Promise<void>(resolve => { releaseExchange = resolve })
  let signalExchange!: (status: number) => void
  const exchangeCommitted = new Promise<number>(resolve => { signalExchange = resolve })

  await page.route("**/api/backend/v1/auth/portal/start", async route => {
    // The isolated request must leave the shared browser cookie jar untouched.
    const response = await transport.fetch(route.request())
    signalStart(response.status())
    await startDelay
    await route.fulfill({ response })
  })
  await page.route("**/en/backend/authorize?**", route => route.abort())
  await other.route("**/api/backend/v1/auth/portal/exchange", async route => {
    const response = await route.fetch()
    signalExchange(response.status())
    await exchangeDelay
    await route.fulfill({ response })
  })
  try {
    await page.goto("/")
    await page.getByRole("button", { name: "Continue with Payment Portal" }).click()
    expect(await startCommitted).toBe(200)
    await other.goto("/")
    const signIn = portalSignIn(other, "newer-first-start")
    const exchanged = await Promise.race([exchangeCommitted, signIn.then(() => 0)])
    expect(exchanged).toBe(200)
    const delayed = page.waitForResponse(response => response.url().endsWith("/v1/auth/portal/start"))
    releaseStart()
    expect(await (await delayed).finished()).toBeNull()
    releaseExchange()
    await signIn
    expect((await other.request.get("/api/backend/v1/auth/session")).status()).toBe(200)
  } finally {
    releaseStart()
    releaseExchange()
    await transport.dispose()
    await other.close()
  }
})


test("startup data outage still allows local sign-out", async ({ page }) => {
  await page.goto("/")
  await portalSignIn(page, "initial-data-outage-logout")
  await page.route("**/api/backend/v1/profile", route => route.fulfill({
    status: 503, json: { error: { code: "service_unavailable", message: "Unavailable", details: [] } },
  }))
  await page.reload()
  const signOut = page.getByRole("button", { name: "Sign out", exact: true })
  await expect(signOut).toBeVisible()
  await signOut.click()
  await expect.poll(async () => (await page.request.get("/api/backend/v1/auth/session")).status()).toBe(401)
})
