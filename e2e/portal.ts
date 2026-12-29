import { expect, type Page } from "@playwright/test"

export async function portalSignIn(page: Page, fixtureUser: string, beforeRedirect?: () => Promise<void>) {
  const authorize = "**/en/backend/authorize?**"
  await page.route(authorize, async route => {
    const url = new URL(route.request().url())
    url.searchParams.set("fixture_user", fixtureUser)
    await route.continue({ url: url.toString() })
  })
  try {
    await beforeRedirect?.()
    const callback = page.waitForRequest(request => request.url().endsWith("/v1/auth/portal/exchange"))
    await page.getByRole("button", { name: /Continue with Payment Portal|Войти через Payment Portal/ }).click()
    const exchange = await callback
    expect(exchange.headers().referer).toBeUndefined()
    await page.waitForURL(url => url.pathname === "/" && !url.hash)
  } finally {
    await page.unroute(authorize)
  }
}
