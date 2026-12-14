// Before the first paint, so a dark-mode user never sees a white flash. A file and not an inline
// <script>, so the Content-Security-Policy can forbid inline scripts (lib/theme.ts does the rest).
try {
  var choice = localStorage.getItem('theme') || 'system'
  var dark =
    choice === 'dark' || (choice === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
} catch (e) {
  // Storage can be refused (private browsing): main.tsx applies the theme a moment later.
}
