// Typed access to the Telegram Mini App object (telegram-web-app.js).
// Outside Telegram the object still exists but initData is empty.

interface TelegramBackButton {
  show(): void
  hide(): void
  onClick(callback: () => void): void
  offClick(callback: () => void): void
}

interface TelegramHaptics {
  impactOccurred(style: 'light' | 'medium' | 'heavy' | 'rigid' | 'soft'): void
  notificationOccurred(type: 'error' | 'success' | 'warning'): void
  selectionChanged(): void
}

interface TelegramWebApp {
  initData: string
  colorScheme: 'light' | 'dark'
  ready(): void
  expand(): void
  BackButton?: TelegramBackButton
  HapticFeedback?: TelegramHaptics
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TelegramWebApp }
  }
}

export function useTelegram() {
  const webApp = import.meta.client ? window.Telegram?.WebApp : undefined
  const initData = webApp?.initData ?? ''

  return {
    webApp,
    initData,
    inTelegram: initData.length > 0,
    tapFeedback: () => webApp?.HapticFeedback?.selectionChanged(),
    successFeedback: () => webApp?.HapticFeedback?.notificationOccurred('success'),
    errorFeedback: () => webApp?.HapticFeedback?.notificationOccurred('error'),
  }
}
