// Close a sheet with Escape (keyboard and desktop Telegram users).
export function useEscapeKey(onEscape: () => void): void {
  const handler = (event: KeyboardEvent) => {
    if (event.key === 'Escape') onEscape()
  }
  onMounted(() => window.addEventListener('keydown', handler))
  onUnmounted(() => window.removeEventListener('keydown', handler))
}
