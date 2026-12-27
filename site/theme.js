// Runs before the page is drawn, so a dark page never flashes white first.
try {
  const saved = localStorage.getItem("theme");
  if (saved === "dark" || saved === "light") document.documentElement.dataset.theme = saved;
} catch { /* Storage can be blocked. The system's setting is used then. */ }
