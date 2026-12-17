import { expect, test, type Locator, type Page } from "@playwright/test"
import { derivePassword } from "../lib/web/password"
import { defaultProfile, detectedJob, goAnalysis } from "../lib/mock-data"
import { webMessages } from "../lib/i18n/web-messages"
import type { Locale } from "../lib/types"

const password = "correct horse battery staple"

async function watchClipboard(page: Page) {
  // Replace the external clipboard boundary, never the user's system clipboard.
  // The probe is installed before application scripts and again after reload.
  await page.addInitScript(() => {
    const probe = { value: "User clipboard content", writes: [] as string[], permissions: [] as string[] }
    Object.assign(window, { fitcheckClipboardProbe: probe })
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
      readText: async () => probe.value,
      writeText: async (value: string) => { probe.writes.push("writeText"); probe.value = value },
      write: async () => { probe.writes.push("write"); probe.value = "Replaced by ClipboardItem" },
    } })
    const execCommand = document.execCommand.bind(document)
    document.execCommand = (command, ...args) => {
      if (/^(copy|cut)$/i.test(command)) {
        probe.writes.push(command)
        probe.value = "Replaced by execCommand"
        return true
      }
      return execCommand(command, ...args)
    }
    const query = navigator.permissions.query.bind(navigator.permissions)
    navigator.permissions.query = descriptor => {
      if (String(descriptor.name).startsWith("clipboard-")) probe.permissions.push(descriptor.name)
      return query(descriptor)
    }
  })
}

async function expectClipboardUntouched(page: Page) {
  expect(await page.evaluate(() => (window as unknown as {
    fitcheckClipboardProbe: { value: string; writes: string[]; permissions: string[] }
  }).fitcheckClipboardProbe)).toEqual({ value: "User clipboard content", writes: [], permissions: [] })
}

async function register(page: Page, email: string, locale: Locale = "en", onVerification?: () => Promise<void>) {
  const copy = webMessages[locale]
  await page.goto("/")
  if (locale === "ru") await page.getByRole("button", { name: "RU", exact: true }).click()
  await page.getByLabel(copy.email, { exact: true }).fill(email)
  await page.getByLabel(copy.password, { exact: true }).fill(password)
  await page.getByRole("button", { name: copy.createAccount, exact: true }).click()
  await expect(page.getByRole("heading", { name: locale === "ru" ? "Подтвердите email" : "Verify your email" })).toBeVisible()
  await onVerification?.()
  const mail = await page.request.get(`http://127.0.0.1:38154/testing/mail?email=${encodeURIComponent(email)}`)
  await page.getByLabel(locale === "ru" ? "Код подтверждения" : "Verification code").fill((await mail.json()).token)
  await page.getByRole("button", { name: locale === "ru" ? "Подтвердить" : "Verify", exact: true }).click()
  await expect(page.getByRole("heading", { name: copy.completeProfileTitle })).toBeVisible()
}
async function profile(page: Page, locale: Locale = "en") {
  const copy = webMessages[locale]
  await page.getByLabel(copy.specialization, { exact: true }).fill("Frontend Developer")
  await page.getByPlaceholder(copy.skillsPlaceholder).fill("React")
  await page.getByPlaceholder(copy.skillsPlaceholder).press("Enter")
  await page.getByLabel(copy.preferredRate, { exact: true }).fill("65")
  await page.getByRole("checkbox", { name: copy.workRemote, exact: true }).check()
  await page.getByRole("button", { name: copy.saveProfile, exact: true }).click()
  await expect(page.getByRole("heading", { name: copy.chooseVacancyTitle })).toBeVisible()
}
async function task(page: Page, title: string, locale: Locale = "en", description = "Build a React application with TypeScript and accessible forms for customers.", onScreen?: (screen: string) => Promise<void>) {
  const copy = webMessages[locale]
  await page.getByRole("button", { name: copy.pasteText, exact: true }).click()
  await page.getByLabel(copy.vacancyTitle, { exact: true }).fill(title)
  await page.getByLabel(copy.vacancyDescription, { exact: true }).fill(description)
  await onScreen?.("manual-input")
  await page.getByRole("button", { name: copy.reviewVacancy, exact: true }).click()
  await onScreen?.("review")
  const [admission] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith("/v1/analysis-jobs") && response.request().method() === "POST"),
    page.getByRole("button", { name: copy.analyzeVacancy, exact: true }).click(),
  ])
  return admission.json() as Promise<{ jobId: string }>
}
async function login(page: Page, email: string, locale: Locale = "en") {
  const copy = webMessages[locale]
  await page.goto("/")
  if (locale === "ru") await page.getByRole("button", { name: "RU", exact: true }).click()
  await page.getByRole("button", { name: copy.switchToSignIn }).click()
  await page.getByLabel(copy.email, { exact: true }).fill(email)
  await page.getByLabel(copy.password, { exact: true }).fill(password)
  await page.getByRole("button", { name: copy.signIn, exact: true }).click()
  await expect(page.getByRole("button", { name: copy.signOut, exact: true })).toBeVisible()
}

async function checkContrast(page: Page) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme })
    const ratios = await page.evaluate(dark => {
      const styles = getComputedStyle(document.documentElement)
      const token = (name: string) => styles.getPropertyValue(name).trim()
      const canvas = document.createElement("canvas")
      canvas.width = canvas.height = 1
      const context = canvas.getContext("2d")!
      function rgba(color: string) {
        context.clearRect(0, 0, 1, 1)
        context.fillStyle = color
        context.fillRect(0, 0, 1, 1)
        return Array.from(context.getImageData(0, 0, 1, 1).data)
      }
      function luminance(rgb: number[]) {
        const values = rgb.slice(0, 3).map(channel => {
          const value = channel / 255
          return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
        })
        return values[0] * 0.2126 + values[1] * 0.7152 + values[2] * 0.0722
      }
      function contrast(foreground: string, background: string, surface: string) {
        const fill = rgba(background)
        const base = rgba(surface)
        const alpha = fill[3] / 255
        const composite = base.map((channel, index) => channel * (1 - alpha) + fill[index] * alpha)
        const values = [luminance(rgba(foreground)), luminance(composite)].sort((a, b) => a - b)
        return (values[1] + 0.05) / (values[0] + 0.05)
      }
      // Conservative tinted backgrounds for glass surfaces in each theme.
      const surface = dark ? "#383875" : "#c3d5ff"
      const primaryStops = token("--glass-fill-accent").match(/#[a-f0-9]{3,8}\b|rgba?\([^)]+\)/gi) ?? []
      const secondaryStops = token("--glass-fill-soft").match(/#[a-f0-9]{3,8}\b|rgba?\([^)]+\)/gi) ?? []
      return {
        body: contrast(token("--text"), surface, surface),
        muted: contrast(token("--text-secondary"), surface, surface),
        link: contrast(token("--brand-text"), surface, surface),
        primary: Math.min(...primaryStops.map(stop => contrast("#ffffff", stop, surface))),
        secondary: Math.min(...secondaryStops.map(stop => contrast(token("--brand-text"), stop, surface))),
        success: contrast(token("--positive-text"), token("--positive-soft"), surface),
        warning: contrast(token("--warning-text"), token("--warning-soft"), surface),
        danger: contrast(token("--negative-text"), token("--negative-soft"), surface),
      }
    }, colorScheme === "dark")
    for (const [name, ratio] of Object.entries(ratios)) {
      expect(Number.isFinite(ratio), `${colorScheme} ${name}`).toBe(true)
      expect(ratio, `${colorScheme} ${name}`).toBeGreaterThanOrEqual(4.5)
    }
  }
}

async function checkLayout(page: Page, locale: Locale, screen: string) {
  const viewport = page.viewportSize()
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" })
    for (const width of [320, 360, 390, 1280]) {
      await page.setViewportSize({ width, height: 900 })
      await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      const clippedButtons = await page.locator("button:visible").evaluateAll(buttons =>
        buttons.filter(button => {
          if (button.scrollWidth > button.clientWidth + 1 || button.scrollHeight > button.clientHeight + 1) return true
          const bounds = button.getBoundingClientRect()
          const walker = document.createTreeWalker(button, NodeFilter.SHOW_TEXT)
          while (walker.nextNode()) {
            if (!walker.currentNode.textContent?.trim()) continue
            const range = document.createRange()
            range.selectNodeContents(walker.currentNode)
            for (const rect of range.getClientRects()) {
              if (rect.left < bounds.left - 1 || rect.right > bounds.right + 1 || rect.top < bounds.top - 1 || rect.bottom > bounds.bottom + 1) return true
            }
          }
          return false
        }).map(button => button.textContent?.trim()))
      expect(clippedButtons, `${screen}, ${colorScheme}, ${width}px`).toEqual([])
      if (width === 1280 && (screen === "result" || screen === "demo-result")) {
        const copy = webMessages[locale]
        const hero = (await page.getByRole("group", { name: copy.fitScore }).locator("..").boundingBox())!
        const strengths = (await page.getByRole("heading", { name: copy.strengths }).locator("..").boundingBox())!
        const risks = (await page.getByRole("heading", { name: copy.risks }).locator("..").boundingBox())!
        const breakdown = (await page.getByRole("heading", { name: copy.fitBreakdown }).locator("..").boundingBox())!
        expect(strengths.y).toBeGreaterThanOrEqual(hero.y + hero.height)
        expect(risks.y).toBeCloseTo(strengths.y, 0)
        expect(risks.x).toBeGreaterThan(strengths.x)
        expect(breakdown.y).toBeGreaterThanOrEqual(strengths.y + strengths.height)
        await expect.poll(async () => {
          const currentHero = (await page.getByRole("group", { name: copy.fitScore }).locator("..").boundingBox())!
          const currentBreakdown = (await page.getByRole("heading", { name: copy.fitBreakdown }).locator("..").boundingBox())!
          return Math.abs(currentHero.width - currentBreakdown.width)
        }).toBeLessThan(1)
      }
      if (width === 1280 && screen === "history") {
        const rows = page.locator("article > button")
        const first = (await rows.first().boundingBox())!
        const second = (await rows.nth(1).boundingBox())!
        const score = (await rows.first().locator(":scope > span").boundingBox())!
        const title = (await rows.first().getByRole("heading").boundingBox())!
        expect(second.x).toBeCloseTo(first.x, 0)
        expect(second.y).toBeGreaterThan(first.y + first.height)
        expect(score.x + score.width).toBeLessThan(title.x)
      }
      if (width === 390 || width === 1280) {
        await page.screenshot({ path: test.info().outputPath(`${screen}-${locale}-${colorScheme}-${width}.png`), fullPage: true })
      }
    }
  }
  if (viewport) await page.setViewportSize(viewport)
  await page.emulateMedia({ colorScheme: null, reducedMotion: null })
}

async function checkOpaqueButtonContrast(button: Locator) {
  await expect.poll(() => button.evaluate(element => {
    const styles = getComputedStyle(element)
    const canvas = document.createElement("canvas")
    canvas.width = canvas.height = 1
    const context = canvas.getContext("2d")!
    function luminance(color: string) {
      context.clearRect(0, 0, 1, 1)
      context.fillStyle = color
      context.fillRect(0, 0, 1, 1)
      const pixels = Array.from(context.getImageData(0, 0, 1, 1).data)
      if (pixels[3] !== 255) return NaN
      const channels = pixels.slice(0, 3).map(channel => {
        const value = channel / 255
        return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
      })
      return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
    }
    if (styles.opacity !== "1" || styles.filter !== "none" || styles.backgroundImage !== "none") return 0
    const [dark, light] = [luminance(styles.color), luminance(styles.backgroundColor)].sort((a, b) => a - b)
    return (light + 0.05) / (dark + 0.05)
  })).toBeGreaterThanOrEqual(4.5)
}

async function checkProfileControls(page: Page, locale: Locale, email: string) {
  const copy = webMessages[locale]
  const suggest = page.getByRole("button", { name: copy.suggestSkills, exact: true })
  const destructive = page.getByRole("button", { name: copy.deleteAccount, exact: true })
  const originalViewport = page.viewportSize()!
  await expect(suggest).toBeDisabled()
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" })
    await checkOpaqueButtonContrast(suggest)
    await destructive.scrollIntoViewIfNeeded()
    await checkOpaqueButtonContrast(destructive)
    const defaultBackground = await destructive.evaluate(element => getComputedStyle(element).backgroundColor)
    await destructive.hover()
    await expect.poll(() => destructive.evaluate(element => getComputedStyle(element).backgroundColor)).not.toBe(defaultBackground)
    await checkOpaqueButtonContrast(destructive)
    await page.mouse.move(0, 0)
  }
  const name = page.locator("header").getByText(email.split("@")[0], { exact: true })
  for (const width of [640, 768, 1023, 1280]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(name).toBeVisible()
    expect(await name.evaluate(element => element.scrollWidth <= element.clientWidth + 1 && element.scrollHeight <= element.clientHeight + 1)).toBe(true)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
  await page.setViewportSize(originalViewport)
  await page.emulateMedia({ colorScheme: null, reducedMotion: null })
  await page.getByLabel(copy.specialization, { exact: true }).fill("Accessibility Engineer")
  await suggest.click()
  const longSkill = page.getByRole("button", { name: "CrossBrowserAccessibilityEngineeringAndComplexInteractiveInterfaceDevelopment", exact: true })
  await expect(longSkill).toBeVisible({ timeout: 15_000 })
  await expect(page.getByRole("button", { name: "Интеграция и автоматизация сложных пользовательских интерфейсов", exact: true })).toBeVisible()
  await checkLayout(page, locale, "long-skill-suggestions")
  await page.setViewportSize({ width: 320, height: 900 })
  expect((await longSkill.boundingBox())!.height).toBeGreaterThan(28)
  await page.setViewportSize(originalViewport)
}

for (const locale of ["en", "ru"] as const) test(`demo → claim recovery → second browser profile/history (${locale})`, async ({ page, browser }) => {
  test.setTimeout(120_000)
  const copy = webMessages[locale]
  const ru = locale === "ru"
  const demoTitle = ru ? "Разработка React-приложения с длинным названием задачи и интеграцией внешних систем" : "Demo React task with a long title and integration with multiple external systems"
  const persistedTitle = "Persisted React task"
  const screenshot = (screen: string) => checkLayout(page, locale, screen)
  const errors: string[] = []
  page.on("pageerror", error => errors.push(error.message))
  await page.goto("/")
  if (ru) await page.getByRole("button", { name: "RU", exact: true }).click()
  await expect(page.getByLabel(copy.email, { exact: true })).toBeVisible()
  await checkContrast(page)
  await page.keyboard.press("Tab")
  expect(await page.evaluate(() => {
    const focused = document.activeElement
    return focused?.matches(":focus-visible") && getComputedStyle(focused).outlineStyle !== "none"
  })).toBe(true)
  await screenshot("registration")
  await page.getByRole("button", { name: copy.switchToSignIn }).click()
  await screenshot("sign-in")
  await page.goto("/auth/password-reset")
  await expect(page.getByRole("heading", { name: ru ? "Восстановление пароля" : "Reset password" })).toBeVisible()
  await screenshot("password-reset")
  await page.goto("/")
  if (ru) await page.getByRole("button", { name: "RU", exact: true }).click()
  await page.getByRole("button", { name: copy.tryDemo }).click()
  await expect(page.getByText(ru ? "Лимит демо — один анализ. После подтверждения email результат можно сохранить в аккаунт." : "The demo allows one analysis. Verify your email to save the result to your account.")).toBeVisible()
  await expect(page.getByRole("heading", { name: copy.completeProfileTitle })).toBeVisible()
  await screenshot("demo-profile")
  await profile(page, locale)
  await screenshot("demo-source")
  const demo = await task(page, demoTitle, locale)
  await expect(page.getByText(demoTitle, { exact: true })).toBeVisible({ timeout: 15_000 })
  await screenshot("demo-result")
  const demoResource = (await (await page.request.get(`/api/backend/v1/jobs/${demo.jobId}`)).json()).result
  const quota = await (await page.request.get("/api/backend/v1/quota?mode=guest")).json()
  expect(quota).toMatchObject({ remaining: 0, registrationRequired: true, operations: { analysis: { limit: 1, consumed: 1 } } })
  await page.getByRole("button", { name: ru ? "Создать аккаунт / войти" : "Create account / sign in" }).click()
  const email = `e2e-${locale}-long-account-name-for-header-${Date.now()}@example.com`
  await register(page, email, locale, () => screenshot("verification"))
  await screenshot("profile")
  await checkProfileControls(page, locale, email)
  const keys: (string | undefined)[] = []
  let failRefresh = false
  await page.route("**/api/backend/v1/guest-claims", async route => {
    keys.push(route.request().headers()["idempotency-key"])
    const response = await route.fetch()
    expect(response.status()).toBe(200)
    if (keys.length === 1) await route.abort("failed") // Receipt persisted, response lost.
    else { failRefresh = true; await route.fulfill({ response }) }
  })
  await page.route("**/api/backend/v1/profile", async route => {
    if (failRefresh && route.request().method() === "GET") {
      failRefresh = false
      await route.fulfill({ status: 503, json: { error: { code: "service_unavailable", message: "Unavailable", details: [] } } })
    } else await route.continue()
  })
  const claim = page.getByRole("button", { name: ru ? "Сохранить демо в аккаунт" : "Save demo to account" })
  await claim.click()
  await expect(page.getByRole("status")).toHaveText(ru ? "Не удалось связаться с сервером. Попробуйте снова." : "Could not reach the server. Try again.")
  await claim.click()
  const reload = page.getByRole("button", { name: ru ? "Обновить данные аккаунта" : "Reload account data" })
  await expect(reload).toBeEnabled()
  await reload.click()
  await expect(page.getByText(ru ? "Демо перенесено в аккаунт." : "Demo saved to your account.")).toBeVisible()
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])
  const claimed = await (await page.request.get("/api/backend/v1/history?limit=100")).json()
  expect(claimed.items).toHaveLength(1)
  expect(claimed.items[0].analysisId).toBe(demoResource.analysisId)
  expect(claimed.items[0].snapshot).toEqual(demoResource.snapshot)
  expect((await (await page.request.get("/api/backend/v1/profile")).json()).profile).toEqual(demoResource.snapshot.profile)
  await page.getByRole("button", { name: copy.newAnalysis, exact: true }).first().click()
  await screenshot("source")
  await task(page, persistedTitle, locale, undefined, screenshot)
  await page.reload()
  await expect(page.getByText(persistedTitle, { exact: true })).toBeVisible({ timeout: 15_000 })
  await screenshot("result")
  const result = await page.request.get("/api/backend/v1/history?limit=100")
  const items = (await result.json()).items
  expect(items).toHaveLength(2)
  const analysisId = items.find((entry: { snapshot: { vacancy: { title: string } } }) => entry.snapshot.vacancy.title === persistedTitle).analysisId
  const otherDevice = await browser.newContext({ viewport: { width: 375, height: 900 } })
  const other = await otherDevice.newPage()
  await login(other, email, locale)
  await other.getByRole("button", { name: copy.profile, exact: true }).first().click()
  await expect(other.getByLabel(copy.specialization, { exact: true })).toHaveValue("Frontend Developer")
  await expect(other.getByLabel(copy.preferredRate, { exact: true })).toHaveValue("65")
  await other.getByRole("button", { name: copy.history, exact: true }).first().click()
  await expect(other.getByRole("button", { name: new RegExp(persistedTitle) })).toBeVisible()
  await expect(other.getByRole("button", { name: new RegExp(demoTitle) })).toBeVisible()
  await checkLayout(other, locale, "history")
  await other.getByLabel(`${ru ? "Статус отклика" : "Application status"}: ${persistedTitle}`).selectOption("applied")
  await expect(other.getByLabel(`${ru ? "Статус отклика" : "Application status"}: ${persistedTitle}`)).toHaveValue("applied")
  await other.getByRole("combobox", { name: copy.historyVerdictFilter }).selectOption("NO_GO")
  await expect(other.getByRole("button", { name: new RegExp(demoTitle) })).toHaveCount(0)
  await other.getByRole("combobox", { name: ru ? "Фильтр по статусу отклика" : "Filter application status" }).selectOption("applied")
  await expect(other.getByRole("button", { name: new RegExp(persistedTitle) })).toBeVisible()
  await other.getByLabel(`${ru ? "Статус отклика" : "Application status"}: ${persistedTitle}`).selectOption("hired")
  await expect(other.getByText(copy.historyNoMatches)).toBeVisible()
  await checkLayout(other, locale, "empty-history")
  await other.getByRole("button", { name: copy.historyResetFilters }).click()
  await expect(other.getByRole("button", { name: new RegExp(demoTitle) })).toBeVisible()
  await expect(other.getByRole("button", { name: new RegExp(persistedTitle) })).toBeVisible()
  await expect(other.getByLabel(`${ru ? "Статус отклика" : "Application status"}: ${persistedTitle}`)).toHaveValue("hired")
  expect(await other.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  await other.screenshot({ path: test.info().outputPath(`history-filters-${locale}.png`), fullPage: true })
  if (!ru) {
  const strangerContext = await browser.newContext()
  const stranger = await strangerContext.newPage()
  await register(stranger, `stranger-${Date.now()}@example.com`)
  expect((await stranger.request.get(`/api/backend/v1/analyses/${analysisId}`)).status()).toBe(404)
  expect((await stranger.request.get("/api/backend/v1/history")).ok()).toBe(true)
  expect((await (await stranger.request.get("/api/backend/v1/history")).json()).items).toEqual([])
  await strangerContext.close()
  }
  await other.getByRole("button", { name: new RegExp(persistedTitle) }).click()
  await expect(other.getByRole("heading", { name: copy.fitBreakdown, exact: true })).toBeVisible()
  await expect(other.getByRole("heading", { name: persistedTitle, exact: true })).toBeVisible()
  await otherDevice.close()
  expect(errors).toEqual([])
})

test("legacy import retries preserve server records and do not duplicate history", async ({ page }) => {
  await register(page, `import-${Date.now()}@example.com`)
  const oldEmail = "legacy@example.com"
  const digest = await derivePassword(password)
  await page.evaluate(async ({ oldEmail, digest, defaultProfile, detectedJob, goAnalysis }) => {
    const opened = indexedDB.open("fitcheck-web", 1)
    opened.onupgradeneeded = () => {
      const db = opened.result
      db.createObjectStore("users", { keyPath: "id" }).createIndex("email", "email", { unique: true })
      db.createObjectStore("profiles", { keyPath: "userId" })
      db.createObjectStore("preferences", { keyPath: "userId" })
      db.createObjectStore("drafts", { keyPath: "userId" })
      db.createObjectStore("history", { keyPath: "id" }).createIndex("userId", "userId")
      db.createObjectStore("meta", { keyPath: "key" })
    }
    const db = await new Promise<IDBDatabase>((resolve, reject) => { opened.onsuccess = () => resolve(opened.result); opened.onerror = () => reject(opened.error) })
    const transaction = db.transaction(["users", "profiles", "history"], "readwrite")
    const userId = crypto.randomUUID()
    const createdAt = new Date().toISOString()
    transaction.objectStore("users").put({ id: userId, name: "Legacy", email: oldEmail, createdAt, password: digest })
    transaction.objectStore("profiles").put({ userId, profile: defaultProfile })
    const job = { ...detectedJob, title: "Imported legacy task" }
    delete job.url
    transaction.objectStore("history").put({ id: crypto.randomUUID(), userId, profile: null, createdAt, job, analysis: goAnalysis })
    await new Promise<void>((resolve, reject) => { transaction.oncomplete = () => resolve(); transaction.onerror = () => reject(transaction.error) })
    db.close()
  }, { oldEmail, digest, defaultProfile, detectedJob, goAnalysis })
  await page.getByLabel("Local account email").fill(oldEmail)
  await page.getByLabel("Local account password").fill(password)
  await page.getByRole("button", { name: "Import / retry" }).click()
  await expect(page.getByText("Imported: 1; skipped: 0; conflicts: 0; invalid: 0.")).toBeVisible({ timeout: 15_000 })
  await page.getByLabel("Local account password").fill(password)
  await page.getByRole("button", { name: "Import / retry" }).click()
  await expect(page.getByText("Imported: 1; skipped: 0; conflicts: 0; invalid: 0.")).toBeVisible({ timeout: 15_000 })
  await page.getByRole("button", { name: "History", exact: true }).first().click()
  await expect(page.getByRole("link", { name: "Task URL" })).toHaveCount(0)
  await page.getByRole("button", { name: /Imported legacy task/ }).click()
  await expect(page.getByText("Imported legacy task", { exact: true })).toBeVisible()
  const history = await (await page.request.get("/api/backend/v1/history")).json()
  expect(history.items).toHaveLength(1)
  expect(history.items[0].snapshot.profile).toBeNull()
  expect(history.items[0].snapshot.vacancy).not.toHaveProperty("url")
})

test("URL and manual analysis leave clipboard untouched; source survives publication and reload", async ({ page, context }) => {
  await watchClipboard(page)
  const errors: string[] = []
  page.on("pageerror", error => errors.push(error.message))
  const sourceUrl = "https://tasks.example.test/projects/n8n/task?ref=history#details"
  await register(page, `source-link-${Date.now()}@example.com`)
  await profile(page)
  await expectClipboardUntouched(page)
  await page.getByLabel("Task URL", { exact: true }).fill(sourceUrl)
  await page.getByRole("button", { name: "Load task", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Review the task" })).toBeVisible()
  await expectClipboardUntouched(page)
  await page.getByLabel("Task title", { exact: true }).fill("Reviewed n8n task")
  await expectClipboardUntouched(page)
  await page.getByRole("button", { name: "Analyze task", exact: true }).click()
  await expect(page.getByText("Reviewed n8n task", { exact: true })).toBeVisible({ timeout: 15_000 })
  await expectClipboardUntouched(page)
  await page.reload()
  await page.getByRole("button", { name: "History", exact: true }).first().click()
  const source = page.getByRole("link", { name: "Task URL", exact: true })
  await expect(source).toHaveAttribute("href", sourceUrl)
  await expect(source).toHaveAttribute("target", "_blank")
  await expect(source).toHaveAttribute("rel", /noopener/)
  await expect(source).toHaveAttribute("rel", /noreferrer/)
  const saved = await (await page.request.get("/api/backend/v1/history?limit=100")).json()
  expect(saved.items).toHaveLength(1)
  expect(saved.items[0].snapshot.vacancy.url).toBe(sourceUrl)
  expect(saved.items[0].snapshot.vacancy.proposalCount).toBe(171)

  // Resolve the external destination locally while exercising a real new tab.
  await context.route("https://tasks.example.test/**", route => route.fulfill({ contentType: "text/html", body: "<title>Original task</title><p>Original task</p>" }))
  const opened = context.waitForEvent("page")
  await source.click()
  const original = await opened
  await expect(original).toHaveURL(sourceUrl)
  expect(await original.evaluate(() => window.opener === null)).toBe(true)
  expect(await original.evaluate(() => document.referrer)).toBe("")
  await original.close()
  await expect(page.getByRole("heading", { name: "Analysis history" })).toBeVisible()
  await expectClipboardUntouched(page)

  await page.getByRole("button", { name: "New analysis", exact: true }).first().click()
  await task(page, "Manual task without URL", "en", "Build reliable n8n workflows connecting webhooks and customer APIs. Remote work, all communication in English. Hourly budget: USD 25-35. Proposals: 248. Average bid: 500 USD.")
  await expect(page.getByText("Manual task without URL", { exact: true })).toBeVisible({ timeout: 15_000 })
  await expectClipboardUntouched(page)
  await page.reload()
  await page.getByRole("button", { name: "History", exact: true }).first().click()
  await expect(source).toHaveCount(1)
  const history = await (await page.request.get("/api/backend/v1/history?limit=100")).json()
  expect(history.items).toHaveLength(2)
  expect(history.items.find((item: { snapshot: { vacancy: { title: string } } }) => item.snapshot.vacancy.title === "Manual task without URL").snapshot.vacancy).not.toHaveProperty("url")
  expect(history.items.find((item: { snapshot: { vacancy: { title: string } } }) => item.snapshot.vacancy.title === "Manual task without URL").snapshot.vacancy).toMatchObject({
    proposalCount: 248, averageBid: 500, averageBidCurrency: "USD", hourlyRateMin: 25, hourlyRateMax: 35, budgetCurrency: "USD",
  })
  await page.getByRole("button", { name: /Manual task without URL/ }).click()
  await expect(page.getByText("Manual task without URL", { exact: true })).toBeVisible()
  await expectClipboardUntouched(page)
  expect(errors).toEqual([])
})
