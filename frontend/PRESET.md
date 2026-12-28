# shadcn/ui Create Preset Configuration

This project was scaffolded into `frontend/` using the official `shadcn` CLI Vite preset flow matching `https://ui.shadcn.com/create`:

```powershell
npx --yes shadcn@latest init --template vite --base radix --preset nova --name frontend --no-monorepo --yes --pointer
```

## Options Recorded
- Template: `vite` (React + TypeScript + Vite)
- Component base: `radix` (`radix-ui`)
- Preset: `nova` (`radix-nova`)
- CSS Variables: enabled (`src/index.css`)
- Pointer cursors: enabled (`--pointer`)
- Font: `@fontsource-variable/geist` (bundled locally for offline runtime)
- Icons: `@phosphor-icons/react` (solid `weight="fill"` icons, bundled locally)
- Routing: `react-router-dom` with `createHashRouter` for compatibility with Python static serving
- Server state: `@tanstack/react-query`
- Tests: `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom`

All dependencies are pinned with exact versions (`--save-exact`) and locked via `package-lock.json`.
No external CDN requests are made at runtime; every font, icon, script, and stylesheet is bundled locally.
