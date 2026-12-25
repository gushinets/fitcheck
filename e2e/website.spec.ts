import { expect, test, type Locator, type Page, type Route } from "@playwright/test"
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
  await page.getByPlaceholder(copy.skillsPlaceholder).fill("React, TypeScript, Docker")
  await page.getByPlaceholder(copy.skillsPlaceholder).press("Enter")
  await page.getByLabel(copy.preferredRate, { exact: true }).fill("65")
  await page.getByRole("checkbox", { name: copy.workRemote, exact: true }).check()
  await page.getByRole("button", { name: copy.saveProfile, exact: true }).click()
  await expect(page.getByRole("heading", { name: copy.chooseVacancyTitle })).toBeVisible()
}
async function task(page: Page, title: string, locale: Locale = "en", description = "Build a React application with TypeScript and accessible forms for customers.", onScreen?: (screen: string) => Promise<void>) {
  const copy = webMessages[locale]
  await page.getByRole("button", { name: copy.pasteText, exact: true }).click()
  await page.getByLabel(copy.vacancyDescription, { exact: true }).fill(`${title}\n${description}`)
  await onScreen?.("manual-input")
  await page.getByRole("button", { name: copy.parseText, exact: true }).click()
  await onScreen?.("review")
  // Hold the real admission request at the browser boundary while capturing the waiting UI.
  // Release it before the recovery/reload assertions, which still exercise the real server.
  const admissionPath = "**/api/backend/v1/analysis-jobs"
  let releaseAdmission!: () => void
  const admissionGate = new Promise<void>(resolve => { releaseAdmission = resolve })
  const holdAdmission = async (route: Route) => {
    if (route.request().method() === "POST") await admissionGate
    await route.continue()
  }
  if (onScreen) await page.route(admissionPath, holdAdmission)
  try {
    const [admission] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith("/v1/analysis-jobs") && response.request().method() === "POST"),
      (async () => {
        try {
          await page.getByRole("button", { name: copy.analyzeVacancy, exact: true }).click()
          if (onScreen) {
            await expect(page.getByRole("status")).toHaveText(copy.analyzingVacancy)
            await onScreen("analyzing")
            await expect(page.getByRole("status")).toHaveText(copy.analyzingVacancy)
          }
        } finally { releaseAdmission() }
      })(),
    ])
    return admission.json() as Promise<{ jobId: string }>
  } finally {
    releaseAdmission()
    if (onScreen) await page.unroute(admissionPath, holdAdmission)
  }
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
    for (const notice of await page.locator(".error-notice:visible").all()) {
      await checkRenderedContrast(notice)
    }
    for (const width of [320, 360, 390, 1280]) {
      await page.setViewportSize({ width, height: 900 })
      await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      expect(await page.locator("main.shell-content").evaluateAll(regions => regions.every(region => region.scrollWidth <= region.clientWidth + 1))).toBe(true)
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
        const content = page.locator("main.shell-content")
        const scroll = await content.count() ? await content.evaluate(main => {
          const previous = main.scrollTop
          main.scrollTop = 0
          return { previous, end: main.scrollHeight - main.clientHeight }
        }) : null
        await page.screenshot({ path: test.info().outputPath(`${screen}-${locale}-${colorScheme}-${width}.png`), fullPage: true })
        if (scroll && scroll.end > 1) {
          await content.evaluate(main => { main.scrollTop = main.scrollHeight })
          await page.screenshot({ path: test.info().outputPath(`${screen}-${locale}-${colorScheme}-${width}-bottom.png`), fullPage: true })
          await content.evaluate((main, previous) => { main.scrollTop = previous }, scroll.previous)
        }
      }
    }
  }
  if (viewport) await page.setViewportSize(viewport)
  await page.emulateMedia({ colorScheme: null, reducedMotion: null })
}

async function checkRenderedContrast(control: Locator, navigation = false) {
  await expect.poll(() => control.evaluate((element, navigation) => {
    const styles = getComputedStyle(element)
    const canvas = document.createElement("canvas")
    canvas.width = canvas.height = 1
    const context = canvas.getContext("2d")!
    function rgba(color: string) {
      context.clearRect(0, 0, 1, 1)
      context.fillStyle = color
      context.fillRect(0, 0, 1, 1)
      return Array.from(context.getImageData(0, 0, 1, 1).data)
    }
    function luminance(pixels: number[]) {
      const channels = pixels.slice(0, 3).map(channel => {
        const value = channel / 255
        return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
      })
      return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
    }
    if (styles.opacity !== "1" || styles.filter !== "none" || styles.backgroundImage !== "none") return 0
    const text = rgba(styles.color)
    let fill = rgba(styles.backgroundColor)
    if (navigation) {
      const panel = getComputedStyle(element.closest("nav")!)
      const surface = rgba(panel.backgroundColor)
      if (surface[3] !== 255 || panel.opacity !== "1" || panel.backgroundImage !== "none" || panel.backdropFilter !== "none") return 0
      const alpha = fill[3] / 255
      fill = surface.map((channel, index) => index === 3 ? 255 : channel * (1 - alpha) + fill[index] * alpha)
    }
    if (text[3] !== 255 || fill[3] !== 255) return 0
    const [dark, light] = [luminance(text), luminance(fill)].sort((a, b) => a - b)
    return (light + 0.05) / (dark + 0.05)
  }, navigation)).toBeGreaterThanOrEqual(4.5)
}

async function checkMobileFocus(page: Page, locale: Locale, screen: string, previous: Locator, field: Locator) {
  const viewport = page.viewportSize()!
  const copy = webMessages[locale]
  await page.setViewportSize({ width: 390, height: 900 })
  const navigation = page.getByRole("navigation", { name: copy.primaryNavigation })
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" })
    await previous.focus()
    await page.keyboard.press("Tab")
    await expect(field).toBeFocused()
    await expect.poll(() => field.evaluate(element => {
      const rect = element.getBoundingClientRect()
      const main = element.closest("main")!
      const area = main.getBoundingClientRect()
      const styles = getComputedStyle(element)
      const outline = parseFloat(styles.outlineWidth) + parseFloat(styles.outlineOffset)
      return element.matches(":focus-visible") && styles.outlineStyle !== "none" && outline > 0 &&
        rect.top - outline >= area.top && rect.bottom + outline <= area.bottom &&
        rect.left - outline >= area.left && rect.right + outline <= area.right &&
        document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === element
    })).toBe(true)
    // Both navigation surfaces sit outside the scrolling content, even after Tab scrolls it.
    const content = page.locator("main.shell-content")
    const contentBox = (await content.boundingBox())!
    const headerBox = (await page.locator("header").boundingBox())!
    const navBox = (await navigation.boundingBox())!
    expect(contentBox.y).toBeGreaterThanOrEqual(headerBox.y + headerBox.height)
    expect(navBox.y).toBeGreaterThanOrEqual(contentBox.y + contentBox.height)
    for (const name of [copy.newAnalysis, copy.history, copy.profile]) {
      await checkRenderedContrast(navigation.getByRole("button", { name, exact: true }), true)
    }
    await page.screenshot({ path: test.info().outputPath(`${screen}-focus-${locale}-${colorScheme}-390.png`) })
  }
  await page.setViewportSize(viewport)
  await page.emulateMedia({ colorScheme: null, reducedMotion: null })
}

async function checkShortViewport(page: Page, locale: Locale) {
  const copy = webMessages[locale]
  const viewport = page.viewportSize()!
  const specialization = page.getByLabel(copy.specialization, { exact: true })
  const skills = page.getByPlaceholder(copy.skillsPlaceholder)
  const lastAction = page.getByRole("button", { name: copy.deleteAccount, exact: true })

  async function checkReachable(control: Locator) {
    await expect(control).toBeFocused()
    await expect.poll(() => control.evaluate(element => {
      const rect = element.getBoundingClientRect()
      const styles = getComputedStyle(element)
      const outline = parseFloat(styles.outlineWidth) + parseFloat(styles.outlineOffset)
      const center = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)
      return element.matches(":focus-visible") && styles.outlineStyle !== "none" && outline > 0 &&
        rect.top - outline >= 0 && rect.bottom + outline <= innerHeight &&
        rect.left - outline >= 0 && rect.right + outline <= innerWidth &&
        center !== null && element.contains(center)
    })).toBe(true)
  }

  // 320x225 CSS px equals the viewport of a 1280x900 window at 400% zoom.
  for (const size of [{ width: 320, height: 225 }, { width: 390, height: 160 }, { width: 768, height: 225 }]) {
    await page.setViewportSize(size)
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" })
      await expect.poll(() => page.evaluate(() => {
        const main = document.querySelector("main.shell-content")!
        return document.scrollingElement!.scrollHeight > innerHeight && main.scrollHeight <= main.clientHeight + 1
      })).toBe(true)
      await specialization.focus()
      // Suggest skills is disabled on the empty profile; Tab reaches the next input.
      await page.keyboard.press("Tab")
      await checkReachable(skills)
      if (size.width === 320) {
        await page.screenshot({ path: test.info().outputPath(`short-viewport-skills-${locale}-${colorScheme}-320x225.png`) })
      }
      await lastAction.focus()
      await checkReachable(lastAction)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width)
      if (size.width === 320) {
        await page.screenshot({ path: test.info().outputPath(`short-viewport-${locale}-${colorScheme}-320x225.png`) })
      }
    }
  }
  await page.setViewportSize(viewport)
  await page.emulateMedia({ colorScheme: null, reducedMotion: null })
}

async function checkProfileControls(page: Page, locale: Locale, email: string) {
  const copy = webMessages[locale]
  const suggest = page.getByRole("button", { name: copy.suggestSkills, exact: true })
  const destructive = page.getByRole("button", { name: copy.deleteAccount, exact: true })
  const originalViewport = page.viewportSize()!
  await expect(suggest).toBeDisabled()
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" })
    await checkRenderedContrast(suggest)
    await destructive.scrollIntoViewIfNeeded()
    await checkRenderedContrast(destructive)
    const defaultBackground = await destructive.evaluate(element => getComputedStyle(element).backgroundColor)
    await destructive.hover()
    await expect.poll(() => destructive.evaluate(element => getComputedStyle(element).backgroundColor)).not.toBe(defaultBackground)
    await checkRenderedContrast(destructive)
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
  const screenshot = async (screen: string) => {
    await checkLayout(page, locale, screen)
    if (screen === "manual-input") {
      await checkMobileFocus(page, locale, screen, page.getByLabel(copy.vacancyDescription, { exact: true }), page.getByRole("button", { name: copy.parseText, exact: true }))
    }
  }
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
  const resetEmailLabel = page.locator('label[for="reset-email"]')
  await expect(resetEmailLabel).toHaveText("Email")
  await expect(resetEmailLabel).toBeVisible()
  await screenshot("password-reset")
  await page.getByLabel("Email", { exact: true }).fill(`reset-visual-${locale}@example.com`)
  await expect(resetEmailLabel).toBeVisible()
  await page.getByRole("button", { name: ru ? "Запросить письмо" : "Request email" }).click()
  await expect(page.getByRole("status")).toHaveText(ru ? "Письмо запрошено. Проверьте почту." : "Email requested. Check your inbox.")
  await page.goto("/auth/password-reset#token=invalid-test-token")
  await page.reload()
  const resetPasswordLabel = page.locator('label[for="reset-password"]')
  await expect(resetPasswordLabel).toHaveText(ru ? "Новый пароль" : "New password")
  await expect(resetPasswordLabel).toBeVisible()
  await screenshot("password-reset-confirm")
  await page.getByLabel(ru ? "Новый пароль" : "New password", { exact: true }).fill(password)
  await expect(resetPasswordLabel).toBeVisible()
  await page.getByRole("button", { name: ru ? "Сохранить пароль" : "Save password" }).click()
  const resetError = page.locator("main").getByRole("alert")
  await expect(resetError).toHaveText(ru ? "Код неверен или истёк. Запросите новое письмо." : "This code is invalid or expired. Request a new email.")
  await checkRenderedContrast(resetError)
  await screenshot("password-reset-error")
  await page.goto("/")
  if (ru) await page.getByRole("button", { name: "RU", exact: true }).click()
  await page.getByRole("button", { name: copy.tryDemo }).click()
  await expect(page.getByText(ru ? "Лимит демо — один анализ. После подтверждения email результат можно сохранить в аккаунт." : "The demo allows one analysis. Verify your email to save the result to your account.")).toBeVisible()
  await expect(page.getByRole("heading", { name: copy.completeProfileTitle })).toBeVisible()
  await screenshot("demo-profile")
  await profile(page, locale)
  await screenshot("demo-source")
  const demo = await task(page, demoTitle, locale, undefined, async screen => {
    if (screen === "analyzing") await screenshot("demo-analyzing")
  })
  await expect(page.getByText(demoTitle, { exact: true })).toBeVisible({ timeout: 15_000 })
  await screenshot("demo-result")
  const demoResource = (await (await page.request.get(`/api/backend/v1/jobs/${demo.jobId}`)).json()).result
  const quota = await (await page.request.get("/api/backend/v1/quota?mode=guest")).json()
  expect(quota).toMatchObject({ remaining: 0, registrationRequired: true, operations: { analysis: { limit: 1, consumed: 1 } } })
  await page.getByRole("button", { name: ru ? "Создать аккаунт / войти" : "Create account / sign in" }).click()
  const email = `e2e-${locale}-long-account-name-for-header-${Date.now()}@example.com`
  await register(page, email, locale, async () => {
    const verificationLabel = page.locator('label[for="verification-code"]')
    const code = ru ? "Код подтверждения" : "Verification code"
    await expect(verificationLabel).toHaveText(code)
    await expect(verificationLabel).toBeVisible()
    await screenshot("verification")
    await page.getByLabel(code, { exact: true }).fill("invalid-test-code")
    await expect(verificationLabel).toBeVisible()
    await page.getByRole("button", { name: ru ? "Подтвердить" : "Verify", exact: true }).click()
    const error = page.locator("main").getByRole("alert")
    await expect(error).toHaveText(ru ? "Код неверен или истёк. Запросите новое письмо." : "This code is invalid or expired. Request a new email.")
    await checkRenderedContrast(error)
    await screenshot("verification-error")
  })
  await screenshot("profile")
  await checkShortViewport(page, locale)
  for (const [id, label, value] of [
    ["import-email", ru ? "Email локального аккаунта" : "Local account email", "legacy-visual@example.com"],
    ["import-password", ru ? "Пароль локального аккаунта" : "Local account password", password],
  ]) {
    const inputLabel = page.locator(`label[for="${id}"]`)
    const input = page.getByLabel(label, { exact: true })
    await expect(inputLabel).toHaveText(label)
    await expect(inputLabel).toBeVisible()
    await input.fill(value)
    await expect(inputLabel).toBeVisible()
    await input.clear()
  }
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
  const claimError = page.locator("main").getByRole("alert")
  await expect(claimError).toHaveText(ru ? "Не удалось связаться с сервером. Попробуйте снова." : "Could not reach the server. Try again.")
  await checkRenderedContrast(claimError)
  await screenshot("claim-error")
  await claim.click()
  const reload = page.getByRole("button", { name: ru ? "Обновить данные аккаунта" : "Reload account data" })
  await expect(reload).toBeEnabled()
  await reload.click()
  await expect(page.getByRole("status")).toHaveText(ru ? "Демо перенесено в аккаунт." : "Demo saved to your account.")
  await expect(claimError).toHaveCount(0)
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
  await checkMobileFocus(other, locale, "history", other.getByRole("button", { name: new RegExp(demoTitle) }), other.getByLabel(`${ru ? "Статус отклика" : "Application status"}: ${demoTitle}`))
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

for (const locale of ["en", "ru"] as const) {
  for (const flow of ["demo", "account"] as const) {
    test(`minimal profile, unknown requirements and persistence (${flow}, ${locale})`, async ({ page }) => {
      const copy = webMessages[locale]
      if (flow === "account") {
        await register(page, `optional-${locale}-${Date.now()}@example.com`, locale)
      } else {
        await page.goto("/")
        if (locale === "ru") await page.getByRole("button", { name: "RU", exact: true }).click()
        await page.getByRole("button", { name: copy.tryDemo }).click()
      }
      await page.getByLabel(copy.specialization, { exact: true }).fill("Frontend Developer")
      await page.getByLabel(copy.skills, { exact: true }).fill("React, TypeScript")
      await page.getByLabel(copy.preferredRate, { exact: true }).fill("25")
      await expect(page.getByRole("button", { name: copy.saveProfile, exact: true })).toBeDisabled()
      await expect(page.getByText(copy.profileSkillsRequired)).toBeVisible()
      await page.getByLabel(copy.skills, { exact: true }).fill("React, TypeScript, Docker")
      await page.getByLabel(copy.preferredRate, { exact: true }).fill("0")
      await expect(page.getByRole("button", { name: copy.saveProfile, exact: true })).toBeDisabled()
      await expect(page.getByText(copy.profileRateRequired)).toBeVisible()
      await page.getByLabel(copy.preferredRate, { exact: true }).fill("25")
      await page.getByRole("button", { name: copy.saveProfile, exact: true }).click()
      await expect(page.getByRole("heading", { name: copy.chooseVacancyTitle })).toBeVisible()
      if (flow === "account") {
        await page.getByRole("button", { name: copy.profile, exact: true }).first().click()
        await page.reload()
        await page.getByRole("button", { name: copy.profile, exact: true }).first().click()
        await expect(page.getByLabel(copy.experience, { exact: true })).toHaveValue("")
        await expect(page.getByLabel(copy.englishLevel, { exact: true })).toHaveValue("")
        for (const checkbox of await page.getByRole("checkbox").all()) await expect(checkbox).not.toBeChecked()
        await page.getByRole("button", { name: copy.newAnalysis, exact: true }).first().click()
      }
      await task(page, "English B2 profile check", locale, "Build a React app. English B2 is required for client calls.")
      await expect(page.getByRole("heading", { name: copy.unverifiedRequirements })).toBeVisible()
      await expect(page.getByRole("note", { name: copy.fitCondition })).toContainText("B2")
      if (flow === "account") {
        await page.reload()
        await page.getByRole("button", { name: copy.history, exact: true }).first().click()
        await page.getByRole("button", { name: /English B2 profile check, 85/ }).click()
        await expect(page.getByRole("heading", { name: copy.unverifiedRequirements })).toBeVisible()
      }
    })
  }
}

for (const locale of ["en", "ru"] as const) {
  for (const flow of ["demo", "account"] as const) {
    test(`AI text draft, retry, corrections and explicit analysis (${flow}, ${locale})`, async ({ page }) => {
      const copy = webMessages[locale], ru = locale === "ru"
      if (flow === "account") await register(page, `text-draft-${locale}-${Date.now()}@example.com`, locale)
      else {
        await page.goto("/")
        if (ru) await page.getByRole("button", { name: "RU", exact: true }).click()
        await page.getByRole("button", { name: copy.tryDemo }).click()
      }
      await profile(page, locale)
      await page.getByRole("button", { name: copy.pasteText, exact: true }).click()
      const source = ru ? "Интеграция React\nСоздайте интерфейс на React и TypeScript для отдела продаж. Бюджет обсудим." : "React integration\nBuild a React and TypeScript interface for the sales team. No budget stated."
      await expect(page.getByLabel(copy.vacancyTitle, { exact: true })).toHaveCount(0)
      await expect(page.getByLabel(copy.vacancySkills, { exact: true })).toHaveCount(0)
      await page.getByLabel(copy.vacancyDescription, { exact: true }).fill(source)
      // Next's route announcer is another alert outside the application. Keep
      // that condition deterministic even when hydration timing differs in CI.
      await page.evaluate(() => {
        const announcer = document.createElement("div")
        announcer.setAttribute("role", "alert")
        announcer.setAttribute("aria-live", "assertive")
        announcer.textContent = "Route announcement"
        announcer.style.cssText = "position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)"
        document.body.append(announcer)
      })
      let analyses = 0, extractions = 0
      page.on("request", request => {
        if (request.method() !== "POST") return
        if (request.url().endsWith("/v1/analysis-jobs")) analyses++
        if (request.url().endsWith("/v1/extractions")) extractions++
      })
      let release!: () => void
      const gate = new Promise<void>(resolve => { release = resolve })
      await page.route("**/api/backend/v1/extractions", async route => {
        await gate
        await route.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ error: { code: "upstream", message: "Try again", details: [] } }) })
      }, { times: 1 })
      await page.getByRole("button", { name: copy.parseText, exact: true }).click()
      await expect(page.getByRole("button", { name: copy.parsingText, exact: true })).toBeDisabled()
      release()
      await expect(page.locator("main").getByRole("alert")).toBeVisible()
      await expect(page.getByLabel(copy.vacancyDescription, { exact: true })).toHaveValue(source)
      await page.getByRole("button", { name: copy.retry, exact: true }).click()
      await expect(page.getByRole("heading", { name: copy.reviewTitle })).toBeVisible()
      for (const field of [copy.fixedBudget, copy.fixedBudgetMax, copy.hourlyRateMin, copy.hourlyRateMax]) await expect(page.getByLabel(field, { exact: true })).toHaveValue("")
      await expect(page.getByLabel(copy.budgetCurrency, { exact: true })).toHaveValue("")
      expect(analyses).toBe(0)
      const correctedTitle = ru ? "Исправленная задача" : "Corrected task"
      await page.getByLabel(copy.vacancyTitle, { exact: true }).fill(correctedTitle)
      await page.getByLabel(copy.vacancyDescription, { exact: true }).fill("Corrected requirements for a production React application.")
      await page.getByLabel(copy.vacancySkills, { exact: true }).fill("React, TypeScript, Docker")
      await page.getByRole("button", { name: copy.backToSelection, exact: true }).click()
      await expect(page.getByLabel(copy.vacancyDescription, { exact: true })).toHaveValue(source)
      if (flow === "account") {
        await page.reload()
        await expect(page.getByLabel(copy.vacancyDescription, { exact: true })).toHaveValue(source)
      }
      await page.getByRole("button", { name: copy.parseText, exact: true }).click()
      await expect(page.getByLabel(copy.vacancyTitle, { exact: true })).toHaveValue(correctedTitle)
      await expect(page.getByLabel(copy.vacancyDescription, { exact: true })).toHaveValue("Corrected requirements for a production React application.")
      expect(extractions).toBe(2)
      await page.getByRole("button", { name: copy.backToSelection, exact: true }).click()
      await expect(page.getByRole("heading", { name: copy.chooseVacancyTitle })).toBeVisible()
      const paidSource = source + (ru ? "\nБюджет: 20 000–50 000 руб." : "\nFixed budget: €250–750")
      await page.getByLabel(copy.vacancyDescription, { exact: true }).fill(paidSource)
      await page.getByRole("button", { name: copy.parseText, exact: true }).click()
      await expect(page.getByLabel(copy.fixedBudget, { exact: true })).toHaveValue(ru ? "20000" : "250")
      await expect(page.getByLabel(copy.fixedBudgetMax, { exact: true })).toHaveValue(ru ? "50000" : "750")
      await expect(page.getByLabel(copy.hourlyRateMin, { exact: true })).toHaveValue("")
      await expect(page.getByLabel(copy.budgetCurrency, { exact: true })).toHaveValue(ru ? "RUB" : "EUR")
      expect(analyses).toBe(0)
      await page.getByLabel(copy.vacancyTitle, { exact: true }).fill(correctedTitle)
      await page.getByLabel(copy.fixedBudget, { exact: true }).fill("300")
      await page.getByLabel(copy.vacancyDescription, { exact: true }).fill("Final corrected requirements for a production React application.")
      await page.getByLabel(copy.vacancySkills, { exact: true }).fill("React, TypeScript, Docker")
      const admitted = page.waitForRequest(request => request.url().endsWith("/v1/analysis-jobs") && request.method() === "POST")
      await page.getByRole("button", { name: copy.analyzeVacancy, exact: true }).click()
      expect((await admitted).postDataJSON().vacancy).toMatchObject({ title: correctedTitle, description: "Final corrected requirements for a production React application.", skills: ["React", "TypeScript", "Docker"], fixedBudget: 300, fixedBudgetMax: ru ? 50000 : 750, budgetCurrency: ru ? "RUB" : "EUR" })
      await expect(page.getByText(correctedTitle, { exact: true })).toBeVisible({ timeout: 15_000 })
      expect(analyses).toBe(1)
    })
  }
}
