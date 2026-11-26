# Examora AI frontend

This Next.js App Router application provides the Phase 1 student, administrator, login,
registration, and settings experiences.

Run `npm install`, then `npm run dev`. Browser API calls use same-origin `/api/*` routes;
configure `BACKEND_URL` in `.env.local` when the FastAPI process is not at
`http://127.0.0.1:8001`.

Verification commands:

```powershell
npm test
npm run lint
npm run typecheck
npm run build
```
