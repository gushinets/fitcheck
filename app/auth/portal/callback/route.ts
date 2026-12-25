import { randomBytes } from "node:crypto"

export const runtime = "nodejs"

export function GET() {
  const nonce = randomBytes(18).toString("base64")
  // The fragment is visible only to this document. Remove it before any await.
  const body = `<!doctype html>
<html lang="en"><meta charset="utf-8"><title>FitCheck sign-in</title>
<main><p id="status">Completing sign-in…</p><a id="retry" href="/" hidden>Return to FitCheck</a></main>
<script nonce="${nonce}">
(async () => {
  const fields = new URLSearchParams(location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
  const fail = () => {
    document.getElementById("status").textContent = "Sign-in could not be completed. Start again from FitCheck.";
    document.getElementById("retry").hidden = false;
  };
  const code = fields.get("code");
  const state = fields.get("state");
  const token = /^[A-Za-z0-9_-]{43}$/;
  if (fields.size !== 2 || !token.test(code || "") || !token.test(state || "")) return fail();
  try {
    const response = await fetch("/api/backend/v1/auth/portal/exchange", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({code, state})
    });
    if (!response.ok) return fail();
    const {returnPath} = await response.json();
    if (typeof returnPath !== "string" || !returnPath.startsWith("/") || new URL(returnPath, location.origin).origin !== location.origin) return fail();
    location.replace(returnPath);
  } catch { fail(); }
})();
</script></html>`
  return new Response(body, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Referrer-Policy": "no-referrer",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": `default-src 'none'; script-src 'nonce-${nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'`,
    },
  })
}
