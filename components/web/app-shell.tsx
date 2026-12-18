"use client"

import type { ReactNode } from "react"
import { BriefcaseBusiness, History, LogOut, Target, UserRound } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { Locale } from "@/lib/types"
import type { LocalUser } from "@/lib/web/types"
import type { WebMessages } from "@/lib/i18n/web-messages"
import { LanguageSwitch } from "./language-switch"

export type WebView = "analyze" | "history" | "profile"

export function AppShell({
  user,
  locale,
  copy,
  activeView,
  onNavigate,
  onLocaleChange,
  onSignOut,
  children,
}: {
  user: LocalUser
  locale: Locale
  copy: WebMessages
  activeView: WebView
  onNavigate: (view: WebView) => void
  onLocaleChange: (locale: Locale) => void
  onSignOut: () => void
  children: ReactNode
}) {
  const navigation = [
    { id: "analyze" as const, label: copy.newAnalysis, icon: BriefcaseBusiness },
    { id: "history" as const, label: copy.history, icon: History },
    { id: "profile" as const, label: copy.profile, icon: UserRound },
  ]

  return (
    <div
      className="app-shell mx-auto grid h-dvh max-w-[1160px] grid-rows-[auto_minmax(0,1fr)_auto] gap-3 overflow-hidden p-3 sm:px-5 md:grid-rows-[auto_minmax(0,1fr)]"
      onFocusCapture={event => {
        const target = event.target
        requestAnimationFrame(() => {
          if (document.activeElement === target && target.matches(":focus-visible")) {
            target.scrollIntoView?.({ block: "nearest", inline: "nearest" })
          }
        })
      }}
    >
      <header className="glass-panel shell-surface rounded-2xl">
        <div className="flex min-h-16 flex-wrap items-center gap-2 px-2 py-2 sm:gap-4 sm:px-4">
          <button type="button" onClick={() => onNavigate("analyze")} className="mr-auto flex shrink-0 items-center gap-2 text-lg font-bold tracking-tight">
            <span className="brand-tile"><Target className="size-5" aria-hidden="true" /></span><span>{copy.productName}</span>
          </button>
          <nav aria-label={copy.primaryNavigation} className="order-last hidden w-full flex-wrap items-center justify-center gap-1 md:flex lg:order-0 lg:w-auto">
            {navigation.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" onClick={() => onNavigate(id)} aria-current={activeView === id ? "page" : undefined} className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${activeView === id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-secondary hover:text-foreground"}`}>
                <Icon className="size-4" aria-hidden="true" />{label}
              </button>
            ))}
          </nav>
          <LanguageSwitch locale={locale} label={copy.language} onChange={onLocaleChange} />
          <div className="hidden min-w-0 max-w-full wrap-anywhere text-sm font-medium sm:block lg:max-w-48">{user.name}</div>
          <Button variant="ghost" size="icon" className="shrink-0" aria-label={copy.signOut} onClick={onSignOut}>
            <LogOut className="size-4" aria-hidden="true" />
          </Button>
        </div>
      </header>
      <main className="shell-content -mx-1 min-h-0 min-w-0 overflow-y-auto overscroll-contain px-1 py-4 lg:py-7">{children}</main>
      <nav aria-label={copy.primaryNavigation} className="glass-panel shell-surface grid grid-cols-3 rounded-2xl p-1.5 md:hidden">
        {navigation.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" onClick={() => onNavigate(id)} aria-current={activeView === id ? "page" : undefined} className={`flex flex-col items-center gap-1 rounded-lg px-2 py-2 text-[11px] font-medium ${activeView === id ? "bg-secondary text-primary" : "text-muted-foreground"}`}>
            <Icon className="size-4" aria-hidden="true" />{label}
          </button>
        ))}
      </nav>
    </div>
  )
}
