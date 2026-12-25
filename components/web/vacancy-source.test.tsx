import { describe, expect, it, vi } from "vitest"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { webMessages } from "@/lib/i18n/web-messages"
import { WebApiError } from "@/lib/web/api"
import { BackendApiError } from "@/lib/backend/client"
import { textDraft } from "@/test-fixtures/text-draft"
import { VacancySource } from "./vacancy-source"

describe("VacancySource", () => {
  it.each(["en", "ru"] as const)("needs only text and shows loading before review (%s)", async locale => {
    const copy = webMessages[locale]
    const onReview = vi.fn()
    let release!: () => void
    const pending = new Promise<void>(resolve => { release = resolve })
    const onLoadText = vi.fn(async (text: string) => { await pending; return textDraft(text) })
    render(<VacancySource copy={copy} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: copy.pasteText }))
    expect(screen.queryByLabelText(copy.vacancyTitle)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(copy.vacancySkills)).not.toBeInTheDocument()
    const text = locale === "ru" ? "Нужен Python разработчик для API, бюджет не указан." : "Build production APIs using Python. Budget not specified."
    await user.type(screen.getByLabelText(copy.vacancyDescription), text)
    await user.click(screen.getByRole("button", { name: copy.parseText }))
    expect(screen.getByRole("button", { name: copy.parsingText })).toBeDisabled()
    expect(onReview).not.toHaveBeenCalled()
    release()
    await waitFor(() => expect(onReview).toHaveBeenCalledWith(expect.objectContaining({ sourceMode: "text", rawSource: text })))
    expect(onLoadText).toHaveBeenCalledExactlyOnceWith(text)
  })

  it("keeps review corrections when returning with unchanged original text, and reparses changed text", async () => {
    const user = userEvent.setup(), onReview = vi.fn(), onLoadText = vi.fn(textDraft)
    const initialDraft = { ...await textDraft("Original task text with sufficient requirements."), title: "Corrected title", description: "Corrected requirements", fixedBudget: 600, budgetCurrency: "EUR" as const }
    render(<VacancySource copy={webMessages.en} initialDraft={initialDraft} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
    expect(screen.getByLabelText("Task description")).toHaveValue(initialDraft.rawSource)
    await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    expect(onReview).toHaveBeenCalledWith(initialDraft)
    expect(onLoadText).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText("Task description"), " Changed source.")
    await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
    expect(onLoadText).toHaveBeenCalledWith(initialDraft.rawSource + " Changed source.")
  })

  it.each(["en", "ru"] as const)("preserves text and allows retry after an error (%s)", async locale => {
    const copy = webMessages[locale], user = userEvent.setup(), onReview = vi.fn()
    const onLoadText = vi.fn().mockRejectedValueOnce(new Error("unavailable")).mockImplementation(textDraft)
    render(<VacancySource copy={copy} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
    await user.click(screen.getByRole("button", { name: copy.pasteText }))
    await user.type(screen.getByLabelText(copy.vacancyDescription), "Original task text with sufficient requirements.")
    await user.click(screen.getByRole("button", { name: copy.parseText }))
    expect(await screen.findByRole("alert")).toBeVisible()
    expect(screen.getByLabelText(copy.vacancyDescription)).toHaveValue("Original task text with sufficient requirements.")
    await user.click(screen.getByRole("button", { name: copy.retry }))
    await waitFor(() => expect(onReview).toHaveBeenCalledOnce())
    expect(onLoadText).toHaveBeenCalledTimes(2)
  })

  it("preserves URL and text buffers while switching input modes", async () => {
    const user = userEvent.setup()
    render(<VacancySource copy={webMessages.en} onLoadUrl={vi.fn()} onLoadText={textDraft} onReview={vi.fn()} />)
    await user.click(screen.getByRole("button", { name: "Paste text" }))
    await user.type(screen.getByLabelText("Task description"), "Pasted task")
    await user.click(screen.getByRole("button", { name: "From URL" }))
    await user.type(screen.getByLabelText("Task URL"), "https://jobs.example/task")
    await user.click(screen.getByRole("button", { name: "Paste text" }))
    expect(screen.getByLabelText("Task description")).toHaveValue("Pasted task")
    await user.click(screen.getByRole("button", { name: "From URL" }))
    expect(screen.getByLabelText("Task URL")).toHaveValue("https://jobs.example/task")
  })

  it.each([
    ["en", "extraction_insufficient"], ["en", "fetch_failed"],
    ["ru", "extraction_insufficient"], ["ru", "fetch_failed"],
  ] as const)("clears URL error when pasting manually (%s, %s)", async (locale, code) => {
    const copy = webMessages[locale], user = userEvent.setup(), onReview = vi.fn()
    const onLoadText = vi.fn(textDraft)
    render(<VacancySource copy={copy} onLoadUrl={async () => { throw new WebApiError(code) }} onLoadText={onLoadText} onReview={onReview} />)
    await user.type(screen.getByLabelText(copy.vacancyUrl), "https://jobs.example/task")
    await user.click(screen.getByRole("button", { name: copy.loadVacancy }))
    expect(await screen.findByRole("alert")).toBeVisible()
    await user.click(screen.getByRole("button", { name: copy.pasteInstead }))
    expect(screen.getByLabelText(copy.vacancyDescription)).toBeVisible()
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: copy.retry })).not.toBeInTheDocument()
    expect(screen.getByRole("button", { name: copy.parseText })).toBeDisabled()
    const text = "Build a production API using Python for the sales team."
    await user.type(screen.getByLabelText(copy.vacancyDescription), text)
    await user.click(screen.getByRole("button", { name: copy.parseText }))
    await waitFor(() => expect(onReview).toHaveBeenCalledWith(expect.objectContaining({ sourceMode: "text", rawSource: text })))
    expect(onLoadText).toHaveBeenCalledExactlyOnceWith(text)
  })

  it("observes first edited input once with its mode and without content", async () => {
    const onInputStarted = vi.fn(), user = userEvent.setup()
    render(<VacancySource copy={webMessages.en} onLoadUrl={vi.fn()} onLoadText={textDraft} onReview={vi.fn()} onInputStarted={onInputStarted} />)
    await user.click(screen.getByRole("button", { name: "Paste text" }))
    expect(onInputStarted).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText("Task description"), "private description")
    expect(onInputStarted.mock.calls).toEqual([["text"]])
  })
})

it.each([false, true])("waits for draft persistence before allowing another text submission (existing: %s)", async existing => {
  const user = userEvent.setup(), onLoadText = vi.fn(textDraft)
  const draft = await textDraft("Build an API for the operations team using Python.")
  let finish!: () => void
  const pending = new Promise<void>(resolve => { finish = resolve })
  const onReview = vi.fn(async () => { await pending })
  render(<VacancySource copy={webMessages.en} initialDraft={existing ? draft : null} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
  if (!existing) {
    await user.click(screen.getByRole("button", { name: "Paste text" }))
    await user.type(screen.getByLabelText("Task description"), draft.description)
  }
  await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
  await waitFor(() => expect(onReview).toHaveBeenCalledOnce())
  expect(screen.getByRole("button", { name: "Reading task…" })).toBeDisabled()
  await user.click(screen.getByRole("button", { name: "Reading task…" }))
  expect(onReview).toHaveBeenCalledOnce()
  expect(onLoadText).toHaveBeenCalledTimes(existing ? 0 : 1)
  finish()
  await waitFor(() => expect(screen.getByRole("button", { name: "Fill draft with AI" })).toBeEnabled())
})

it.each([false, true])("retries saving a prepared draft without parsing again (edited: %s)", async edited => {
  const user = userEvent.setup(), onLoadText = vi.fn(textDraft)
  const onReview = vi.fn().mockRejectedValueOnce(new Error("save unavailable")).mockResolvedValue(undefined)
  render(<VacancySource copy={webMessages.en} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
  await user.click(screen.getByRole("button", { name: "Paste text" }))
  await user.type(screen.getByLabelText("Task description"), "Build an API for the operations team using Python.")
  await user.click(screen.getByRole("button", { name: "Fill draft with AI" }))
  expect(await screen.findByRole("alert")).toBeVisible()
  if (edited) await user.type(screen.getByLabelText("Task description"), " Updated scope.")
  await user.click(screen.getByRole("button", { name: "Try again" }))
  await waitFor(() => expect(onReview).toHaveBeenCalledTimes(2))
  expect(onLoadText).toHaveBeenCalledTimes(edited ? 2 : 1)
  if (!edited) expect(onReview.mock.calls[1][0]).toBe(onReview.mock.calls[0][0])
})

it("retains a URL extraction when saving fails", async () => {
  const user = userEvent.setup(), onLoadUrl = vi.fn(() => textDraft("Build an API for the operations team using Python."))
  const onReview = vi.fn().mockRejectedValueOnce(new Error("save unavailable")).mockResolvedValue(undefined)
  render(<VacancySource copy={webMessages.en} onLoadUrl={onLoadUrl} onLoadText={vi.fn()} onReview={onReview} />)
  await user.type(screen.getByLabelText("Task URL"), "https://jobs.example/task")
  await user.click(screen.getByRole("button", { name: "Load task" }))
  expect(await screen.findByRole("alert")).toBeVisible()
  await user.click(screen.getByRole("button", { name: "Load task" }))
  await waitFor(() => expect(onReview).toHaveBeenCalledTimes(2))
  expect(onLoadUrl).toHaveBeenCalledOnce()
  expect(onReview.mock.calls[1][0]).toBe(onReview.mock.calls[0][0])
})

it.each(["en", "ru"] as const)("shows the text extraction quota rather than analysis quota (%s)", async locale => {
  const user = userEvent.setup(), copy = webMessages[locale], onReview = vi.fn()
  const onLoadText = vi.fn().mockRejectedValue(new BackendApiError(429, "quota_exceeded", "Quota", undefined, []))
  render(<VacancySource copy={copy} onLoadUrl={vi.fn()} onLoadText={onLoadText} onReview={onReview} />)
  await user.click(screen.getByRole("button", { name: copy.pasteText }))
  const source = "Build a production API for the operations team using Python."
  await user.type(screen.getByLabelText(copy.vacancyDescription), source)
  await user.click(screen.getByRole("button", { name: copy.parseText }))
  const alert = await screen.findByRole("alert")
  expect(alert).toHaveTextContent(locale === "ru" ? "Лимит разбора текста исчерпан" : "Your text extraction limit is reached")
  expect(alert).not.toHaveTextContent(locale === "ru" ? "Лимит анализов" : "Your analysis limit")
  expect(screen.getByLabelText(copy.vacancyDescription)).toHaveValue(source)
  expect(onReview).not.toHaveBeenCalled()
})
