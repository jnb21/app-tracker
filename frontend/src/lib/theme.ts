// The theme switch (Settings → Appearance). "system" follows the operating system, live.
// Remembered per browser; index.html applies it before the first paint.

export type ThemeChoice = 'system' | 'light' | 'dark'

const media = window.matchMedia('(prefers-color-scheme: dark)')

export function readTheme(): ThemeChoice {
  try {
    const saved = localStorage.getItem('theme')
    return saved === 'light' || saved === 'dark' ? saved : 'system'
  } catch {
    return 'system'
  }
}

export function applyTheme(choice: ThemeChoice): void {
  const dark = choice === 'dark' || (choice === 'system' && media.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

export function saveTheme(choice: ThemeChoice): void {
  try {
    localStorage.setItem('theme', choice)
  } catch {
    // Private browsing can refuse storage: the choice still applies to this page.
  }
  applyTheme(choice)
}

media.addEventListener('change', () => applyTheme(readTheme()))
