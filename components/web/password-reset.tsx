"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { AccountMessageNotice, type AccountMessage } from "./account-message"
import { createServerWebsite } from "@/lib/web/server"
import { serverErrorMessage } from "@/lib/web/server-errors"
import type { Locale } from "@/lib/types"

export function PasswordReset() {
  const [server] = useState(createServerWebsite)
  const [locale, setLocale] = useState<Locale>("en")
  const [token, setToken] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState<AccountMessage | null>(null)
  const ru = locale === "ru"
  useEffect(() => {
    const timer = setTimeout(() => {
    const stored = localStorage.getItem("fitcheck.locale")
    setLocale(stored === "en" || stored === "ru" ? stored : navigator.language.startsWith("ru") ? "ru" : "en")
    const value = new URLSearchParams(window.location.hash.slice(1)).get("token")
    if (value) { setToken(value); window.history.replaceState(null, "", window.location.pathname) }
    }, 0)
    return () => clearTimeout(timer)
  }, [])
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setStatus(null)
    try {
      if (token) { await server.confirmPasswordReset(token, password); setPassword(""); setStatus({ kind: "success", text: ru ? "Пароль изменён. Войдите снова." : "Password changed. Sign in again." }) }
      else { await server.requestPasswordReset(email); setStatus({ kind: "success", text: ru ? "Письмо запрошено. Проверьте почту." : "Email requested. Check your inbox." }) }
    } catch (error) { setStatus({ kind: "error", text: serverErrorMessage(error, locale) }) } finally { setBusy(false) }
  }
  return <main className="grid min-h-svh place-items-center p-4">
    <section className="glass-panel grid w-full max-w-md gap-5 rounded-3xl p-5 sm:p-8"><h1 className="text-2xl font-semibold">{ru ? "Восстановление пароля" : "Reset password"}</h1>
    <form onSubmit={submit} className="grid gap-4">
      {token ? (
        <div className="space-y-2">
          <Label htmlFor="reset-password">{ru ? "Новый пароль" : "New password"}</Label>
          <Input id="reset-password" type="password" autoComplete="new-password" minLength={15} maxLength={128} required value={password} onChange={event => setPassword(event.target.value)} />
        </div>
      ) : (
        <div className="space-y-2">
          <Label htmlFor="reset-email">Email</Label>
          <Input id="reset-email" type="email" required value={email} onChange={event => setEmail(event.target.value)} />
        </div>
      )}
      <Button type="submit" disabled={busy}>{token ? (ru ? "Сохранить пароль" : "Save password") : (ru ? "Запросить письмо" : "Request email")}</Button>
    </form>
    <AccountMessageNotice message={status} /><Link className="text-primary underline" href="/">{ru ? "Войти в FitCheck" : "Sign in to FitCheck"}</Link>
  </section></main>
}
