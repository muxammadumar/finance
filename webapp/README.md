# Mini App

The Telegram Mini App of the finance tracker: Nuxt 4 (SPA), Vue 3, Tailwind 4.
See the [main README](../README.md) for how it fits in and how to run it with data.

```bash
npm ci
npm test              # unit tests (Vitest)
npm run typecheck
npx nuxi generate     # static build in .output/public, served by the backend under /app/
```

- `app/pages/`: Home, History, Stats, Debts, Add
- `app/components/`: rows, sheets and the charts (DailyStrip, PaceChart, FlowChart)
- `app/composables/useFinance.ts`: every call to `/api/app/*`
- `app/utils/`: money formatting, chart maths, request ordering
