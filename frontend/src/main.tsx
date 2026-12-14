// The shared styles load first, so each component's own CSS (imported by the components) comes
// after them and wins when both style the same element.
import './styles/tokens.css'
import './styles/base.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { applyTheme, readTheme } from './lib/theme'

applyTheme(readTheme())

const root = document.getElementById('root')
if (!root) throw new Error('index.html needs a #root element')
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
