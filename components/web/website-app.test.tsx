import { textDraft } from "@/test-fixtures/text-draft"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import type { WebsiteApi } from "@/lib/web/api"
import { createMemoryWebsiteRepository } from "@/lib/web/memory-repository"
import { defaultProfile, detectedJob, goAnalysis } from "@/lib/mock-data"
import { WebApiError } from "@/lib/web/api"
import { WebsiteApp } from "./website-app"
import { BackendApiError } from "@/lib/backend/client"
import { createHistoryEntry } from "@/lib/web/history"

const api: WebsiteApi = {
  extractVacancyText: textDraft, extractVacancy: vi.fn(),
  analyzeVacancy: vi.fn(),
  suggestSkills: vi.fn(),
}

beforeEach(() => {
  window.localStorage.clear()
})

describe("FitCheck website authentication", () => {
  it("creates a remembered local account and switches language", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    render(<WebsiteApp repository={repository} api={api} />)

    expect(
      await screen.findByText(/profile and history sync/i),
    ).toBeVisible()
    await user.type(screen.getByLabelText("Name"), "Nikita")
    await user.type(screen.getByLabelText("Email"), "me@example.com")
    await user.type(screen.getByLabelText("Password"), "password-123")
    await user.click(screen.getByRole("button", { name: "Create account" }))

    expect(
      await screen.findByRole("heading", {
        name: "Complete your freelancer profile",
      }),
    ).toBeVisible()
    await user.click(screen.getByRole("button", { name: "RU" }))
    expect(
      await screen.findByRole("heading", {
        name: "Заполните профиль фрилансера",
      }),
    ).toBeVisible()
    expect(screen.getAllByText("Новый анализ")).toHaveLength(2)
  })

  it("restores an existing local session", async () => {
    const repository = createMemoryWebsiteRepository()
    await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })

    render(<WebsiteApp repository={repository} api={api} />)

    expect(await screen.findByText("Nikita")).toBeVisible()
    expect(
      screen.getByRole("heading", { name: "Complete your freelancer profile" }),
    ).toBeVisible()
  })

  it("signs out and reports an incorrect local password", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    render(<WebsiteApp repository={repository} api={api} />)

    await user.click(await screen.findByRole("button", { name: "Sign out" }))
    await user.click(
      screen.getByRole("button", { name: "Switch to sign in" }),
    )
    await user.type(screen.getByLabelText("Email"), "me@example.com")
    await user.type(screen.getByLabelText("Password"), "wrong-password")
    await user.click(screen.getByRole("button", { name: "Sign in" }))

    expect(await screen.findByText("Incorrect password")).toBeVisible()
  })

  it("deletes the current local account and all of its browser data", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const localUser = await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    await repository.saveProfile(localUser.id, defaultProfile)
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true)
    render(<WebsiteApp repository={repository} api={api} />)

    await user.click((await screen.findAllByRole("button", { name: "Profile" }))[0])
    await user.click(screen.getByRole("button", { name: "Delete account" }))

    expect(confirm).toHaveBeenCalledWith(
      "Delete your account, profile, drafts, and history from the server?",
    )
    expect(
      await screen.findByRole("heading", { name: "Create your account" }),
    ).toBeVisible()
    expect((await repository.loadSnapshot()).user).toBeNull()
  })
})

describe("FitCheck profile skill suggestions", () => {
  it.each([
    ["suggestions_rate_limit" as const, "Skill suggestions are busy. Try again shortly."],
    ["suggestions_timeout" as const, "Skill suggestions took too long. Try again."],
    ["suggestions_invalid_output" as const, "The suggestion service returned an invalid result."],
    ["suggestions_upstream" as const, "The suggestion service is temporarily unavailable."],
    ["server_not_configured" as const, "Skill suggestions are not configured on the server."],
    ["network_error" as const, "Could not reach the suggestion service."],
    ["invalid_response" as const, "The suggestion service returned an invalid response."],
  ])("shows the localized profile message for %s", async (code, message) => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    render(
      <WebsiteApp
        repository={repository}
        api={{
          extractVacancyText: textDraft, extractVacancy: vi.fn(),
          analyzeVacancy: vi.fn(),
          suggestSkills: async () => {
            throw new WebApiError(code)
          },
        }}
      />,
    )

    await user.type(
      await screen.findByLabelText("Specialization"),
      "Backend Developer",
    )
    await user.click(screen.getByRole("button", { name: "Suggest skills" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(message)
  })

  it("uses the active Russian locale for suggestions and errors", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    const suggestSkills = vi.fn(async () => {
      throw new WebApiError("suggestions_timeout")
    })
    render(
      <WebsiteApp
        repository={repository}
        api={{ extractVacancyText: textDraft, extractVacancy: vi.fn(), analyzeVacancy: vi.fn(), suggestSkills }}
      />,
    )

    await user.click(await screen.findByRole("button", { name: "RU" }))
    await user.type(screen.getByLabelText("Специализация"), "Backend-разработчик")
    await user.click(screen.getByRole("button", { name: "Подобрать навыки" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Подбор навыков занял слишком много времени. Попробуйте снова.",
    )
    expect(suggestSkills).toHaveBeenCalledWith({
      specialization: "Backend-разработчик",
      locale: "ru",
    })
  })
})

describe("FitCheck task workflow", () => {
  it("opens review after loading a Freelancer URL", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const localUser = await repository.createUser({ name: "Nikita", email: "me@example.com", password: "password-123" })
    await repository.saveProfile(localUser.id, defaultProfile)
    render(<WebsiteApp repository={repository} api={{
      ...api,
      extractVacancy: async (url) => ({
        id: "freelancer-draft", sourceMode: "url", sourceUrl: url,
        title: "n8n Automation Developer Needed",
        description: "Build reliable automations using n8n and connect tools, APIs and CRMs.",
        skills: [], updatedAt: "2026-10-07T12:00:00.000Z",
      }),
    }} />)

    await user.type(await screen.findByLabelText("Task URL"), "https://www.freelancer.com/projects/n8n/Automation-Developer-Needed-40731652.html")
    await user.click(screen.getByRole("button", { name: "Load task" }))
    expect(await screen.findByRole("heading", { name: "Review the task" })).toBeVisible()
    expect(screen.getByLabelText("Task title")).toHaveValue("n8n Automation Developer Needed")
    expect(screen.getByLabelText("Task description")).toHaveValue("Build reliable automations using n8n and connect tools, APIs and CRMs.")
  })

  it("returns to source selection with the draft intact and sends a real analysis request", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const localUser = await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    await repository.saveProfile(localUser.id, defaultProfile)
    const analyzeVacancy = vi.fn(async () => goAnalysis)
    render(
      <WebsiteApp
        repository={repository}
        api={{ extractVacancyText: textDraft, extractVacancy: vi.fn(), analyzeVacancy, suggestSkills: vi.fn() }}
      />,
    )

    expect(
      await screen.findByRole("heading", {
        name: "Choose how to add a task",
      }),
    ).toBeVisible()
    await user.click(screen.getByRole("button", { name: "Paste text" }))
    await user.type(
      screen.getByLabelText("Task description"),
      "Build production APIs for a fast-growing SaaS platform.",
    )
    await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    await user.click(
      screen.getByRole("button", { name: "Back to task selection" }),
    )
    expect(screen.getByLabelText("Task description")).toHaveValue("Build production APIs for a fast-growing SaaS platform.")
    await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    await user.click(screen.getByRole("button", { name: "Analyze task" }))

    expect(await screen.findByLabelText("Fit score 82 out of 100")).toBeVisible()
    expect(analyzeVacancy).toHaveBeenCalledWith(
      expect.objectContaining({
        profile: defaultProfile,
        job: expect.objectContaining({ title: "Backend role" }),
        locale: "en",
      }),
    )
    expect((await repository.loadSnapshot()).history).toHaveLength(1)
  })

  it("keeps the reviewed task and skips history when analysis fails", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const localUser = await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    await repository.saveProfile(localUser.id, defaultProfile)
    await repository.saveDraft(localUser.id, {
      id: "draft-1",
      sourceMode: "text",
      title: "Backend role",
      description: "Build production APIs for a fast-growing SaaS platform.",
      skills: ["Python"],
      updatedAt: "2026-08-25T12:00:00.000Z",
    })
    render(
      <WebsiteApp
        repository={repository}
        api={{
          extractVacancyText: textDraft, extractVacancy: vi.fn(),
          analyzeVacancy: async () => {
            throw new WebApiError("analysis_upstream")
          },
          suggestSkills: vi.fn(),
        }}
      />,
    )

    await user.click(await screen.findByRole("button", { name: "Fill draft with AI" }))
    await user.click(screen.getByRole("button", { name: "Analyze task" }))

    expect(
      await screen.findByText("The analysis service is temporarily unavailable"),
    ).toBeVisible()
    expect(screen.getByRole("heading", { name: "Review the task" })).toBeVisible()
    expect((await repository.loadSnapshot()).history).toHaveLength(0)
  })

  it("uses task language in the Russian workflow", async () => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const localUser = await repository.createUser({
      name: "Nikita",
      email: "me@example.com",
      password: "password-123",
    })
    await repository.saveProfile(localUser.id, defaultProfile)
    render(<WebsiteApp repository={repository} api={api} />)

    await user.click(await screen.findByRole("button", { name: "RU" }))

    expect(
      await screen.findByRole("heading", {
        name: "Выберите способ добавления задачи",
      }),
    ).toBeVisible()
    expect(screen.getByLabelText("Ссылка на задачу")).toBeVisible()
  })
})

it("retries failed draft persistence without refreshing or calling extraction again", async () => {
  const user = userEvent.setup(), repository = createMemoryWebsiteRepository()
  const account = await repository.createUser({ name: "Nikita", email: "retry@example.com", password: "password-123" })
  await repository.saveProfile(account.id, defaultProfile)
  const saveDraft = vi.spyOn(repository, "saveDraft")
  saveDraft.mockRejectedValueOnce(new BackendApiError(503, "temporarily_unavailable", "Unavailable", undefined, []))
  const loadSnapshot = vi.spyOn(repository, "loadSnapshot")
  const extractVacancyText = vi.fn(textDraft)
  render(<WebsiteApp repository={repository} api={{ ...api, extractVacancyText }} />)
  await user.click(await screen.findByRole("button", { name: "Paste text" }))
  await user.type(screen.getByLabelText("Task description"), "Build a production API for the operations team using Python.")
  await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
  expect(await screen.findByRole("alert")).toBeVisible()
  await user.click(screen.getByRole("button", { name: "Try again" }))
  expect(await screen.findByRole("heading", { name: "Review the task" })).toBeVisible()
  expect(saveDraft).toHaveBeenCalledTimes(2)
  expect(loadSnapshot).toHaveBeenCalledOnce()
  expect(extractVacancyText).toHaveBeenCalledOnce()
  expect(saveDraft.mock.calls[1][1]).toBe(saveDraft.mock.calls[0][1])
})


describe("draft completion after navigation", () => {
  it.each([
    ["text", "extraction"],
    ["url", "extraction"],
    ["text", "persistence"],
    ["url", "persistence"],
  ] as const)("keeps the selected history result when %s %s finishes late", async (mode, pendingStage) => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const account = await repository.createUser({
      name: "Nikita", email: "me@example.com", password: "password-123",
    })
    await repository.saveProfile(account.id, defaultProfile)
    await repository.addHistory(createHistoryEntry({
      userId: account.id, profile: defaultProfile,
      job: { ...detectedJob, title: "Previously selected audit" }, analysis: goAnalysis,
    }))
    let finish!: () => void
    const pending = new Promise<void>(resolve => { finish = resolve })
    const originalSave = repository.saveDraft.bind(repository)
    const saveDraft = vi.spyOn(repository, "saveDraft").mockImplementation(async (...args) => {
      if (pendingStage === "persistence") await pending
      return originalSave(...args)
    })
    const extract = vi.fn(async () => {
      if (pendingStage === "extraction") await pending
      return textDraft("Build a new production dashboard with Python and React.")
    })
    render(<WebsiteApp repository={repository} api={{ ...api, extractVacancyText: extract, extractVacancy: extract }} />)
    if (mode === "text") {
      await user.click(await screen.findByRole("button", { name: "Paste text" }))
      await user.type(screen.getByLabelText("Task description"), "Build a new production dashboard with Python and React.")
      await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    } else {
      await user.type(await screen.findByLabelText("Task URL"), "https://www.upwork.com/jobs/~123456789")
      await user.click(screen.getByRole("button", { name: "Load task" }))
    }
    expect(extract).toHaveBeenCalledOnce()
    if (pendingStage === "persistence") await waitFor(() => expect(saveDraft).toHaveBeenCalledOnce())
    await user.click(screen.getAllByRole("button", { name: "History" })[0])
    await user.click(screen.getByRole("button", { name: /Previously selected audit, 82/ }))
    expect(await screen.findByLabelText("Fit score 82 out of 100")).toBeVisible()

    await act(async () => { finish(); await pending })

    expect(screen.getByLabelText("Fit score 82 out of 100")).toBeVisible()
    expect(screen.getByRole("heading", { name: "Previously selected audit" })).toBeVisible()
    expect(screen.queryByRole("heading", { name: "Review the task" })).not.toBeInTheDocument()
    if (pendingStage === "extraction") {
      expect(saveDraft).not.toHaveBeenCalled()
      expect((await repository.loadSnapshot()).draft).toBeNull()
    }
  })
})


describe("fractional payment preservation", () => {
  it.each(["USD", "EUR", "RUB"] as const)("keeps 0.003 %s through review, analysis, history and display", async currency => {
    const user = userEvent.setup()
    const repository = createMemoryWebsiteRepository()
    const account = await repository.createUser({
      name: "Nikita", email: "me@example.com", password: "password-123",
    })
    await repository.saveProfile(account.id, defaultProfile)
    const source = `Build the payments dashboard. Fixed budget: 0.003 ${currency}.`
    const analyzeVacancy = vi.fn(async () => goAnalysis)
    render(<WebsiteApp repository={repository} api={{
      ...api, analyzeVacancy,
      extractVacancyText: async text => ({
        ...await textDraft(text), fixedBudget: 0.003, budgetCurrency: currency,
      }),
    }} />)
    await user.click(await screen.findByRole("button", { name: "Paste text" }))
    await user.type(screen.getByLabelText("Task description"), source)
    await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    expect(await screen.findByLabelText("Fixed budget")).toHaveValue(0.003)
    expect((await repository.loadSnapshot()).draft?.fixedBudget).toBe(0.003)
    await user.click(screen.getByRole("button", { name: "Analyze task" }))
    expect(await screen.findByLabelText("Fit score 82 out of 100")).toBeVisible()
    expect(screen.getByText(`0.003 ${currency}`)).toBeVisible()
    expect(analyzeVacancy).toHaveBeenCalledWith(expect.objectContaining({
      job: expect.objectContaining({ fixedBudget: 0.003, budgetCurrency: currency }),
    }))
    const history = (await repository.loadSnapshot()).history
    expect(history[0].job.fixedBudget).toBe(0.003)
    expect(history[0].job.budgetCurrency).toBe(currency)
  })
})
