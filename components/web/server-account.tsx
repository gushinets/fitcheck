"use client"

import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { AccountMessageNotice, type AccountMessage } from "./account-message"
import type { Locale } from "@/lib/types"
import type { ServerWebsite } from "@/lib/web/server"
import { serverErrorMessage } from "@/lib/web/server-errors"

export function ServerAccountTools({ server, locale, refresh }: { server: ServerWebsite; locale: Locale; refresh: () => Promise<void> }) {
  const ru = locale === "ru"
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [status, setStatus] = useState<AccountMessage | null>(null)
  const [busy, setBusy] = useState(false)
  const [pendingRefresh, setPendingRefresh] = useState<string | null>(null)
  async function run(action: () => Promise<string>) {
    setBusy(true); setStatus(null)
    try {
      const message = await action()
      setPendingRefresh(message)
      await refresh()
      setPendingRefresh(null)
      setStatus({ kind: "success", text: message })
    } catch (e) { setStatus({ kind: "error", text: serverErrorMessage(e, locale) }) } finally { setBusy(false) }
  }
  return <section className="mx-auto grid max-w-3xl gap-4 glass-panel rounded-3xl p-6">
    {server.hasGuestClaim() ? <Button disabled={busy || pendingRefresh !== null} onClick={() => run(async () => { await server.claimGuest(); return ru ? "Демо перенесено в аккаунт." : "Demo saved to your account." })}>{ru ? "Сохранить демо в аккаунт" : "Save demo to account"}</Button> : null}
    {pendingRefresh !== null ? <Button disabled={busy} variant="outline" onClick={() => run(async () => pendingRefresh)}>{ru ? "Обновить данные аккаунта" : "Reload account data"}</Button> : null}
    <h2 className="text-lg font-semibold">{ru ? "Перенести данные из этого браузера" : "Import data from this browser"}</h2>
    <p className="text-sm text-muted-foreground">{ru ? "Укажите email и пароль прежнего локального аккаунта. Серверные данные сохранятся; повторный импорт пропускает уже перенесённые записи." : "Enter your previous local account credentials. Existing server data is preserved; retries skip imported records."}</p>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); void run(async () => {
      const report = await server.importLocal(email, password)
      setPassword("")
      return report ? (ru ? `Перенесено: ${report.importedCount}; пропущено: ${report.skippedCount}; конфликты: ${report.conflictCount}; некорректные: ${report.invalidCount}.` : `Imported: ${report.importedCount}; skipped: ${report.skippedCount}; conflicts: ${report.conflictCount}; invalid: ${report.invalidCount}.`) : ""
    }) }}>
      <div className="space-y-2">
        <Label htmlFor="import-email">{ru ? "Email локального аккаунта" : "Local account email"}</Label>
        <Input id="import-email" type="email" required value={email} onChange={event => setEmail(event.target.value)} />
      </div>
      <div className="space-y-2">
        <Label htmlFor="import-password">{ru ? "Пароль локального аккаунта" : "Local account password"}</Label>
        <Input id="import-password" type="password" required autoComplete="off" value={password} onChange={event => setPassword(event.target.value)} />
      </div>
      <Button type="submit" disabled={busy || pendingRefresh !== null}>{busy ? (ru ? "Переносим…" : "Importing…") : (ru ? "Перенести / повторить" : "Import / retry")}</Button>
    </form>
    <AccountMessageNotice message={status} />
  </section>
}
