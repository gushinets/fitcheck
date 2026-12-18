export type AccountMessage = {
  kind: "success" | "error"
  text: string
}

export function AccountMessageNotice({ message }: { message: AccountMessage | null }) {
  if (!message?.text) return null
  if (message.kind === "error") {
    return <p role="alert" className="error-notice text-sm">{message.text}</p>
  }
  return <p role="status" className="text-sm text-muted-foreground">{message.text}</p>
}
