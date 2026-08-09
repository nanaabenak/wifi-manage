---
name: frontend-design
description: >-
  Implements and reviews NetManager React/Vite UI using the preserved V1.00
  visual system (DM Sans, indigo primary, slate surfaces, light-only). Use when
  building or restyling customer/admin pages, components, CSS tokens, layouts,
  or any NetManager frontend work.
---

# NetManager Frontend Design

## Direction

**Preserve V1.00.** Extend existing tokens and layout patterns. Do not invent a new brand look for V1.5 unless the user explicitly requests a redesign.

Source of truth for tokens: `frontend/src/index.css` (`@theme` block).

## Tokens (do not rename casually)

| Role | Token / value |
| --- | --- |
| Font | `--font-sans`: **DM Sans** (already imported) |
| Primary | `--color-primary-*` indigo scale (`#6366f1` / `primary-500`) |
| Surfaces | `--color-surface-*` slate scale |
| Status | `--color-success` / `warning` / `danger` / `info` |
| Theme | **Light only** (`ThemeContext` is light-locked) |

Avoid competing fonts (Inter/Roboto/system-as-hero) and avoid purple-on-white redesigns that fight the existing indigo/slate system.

## Layout patterns

- Admin shell: `Layout` + `Sidebar` + `Header` — keep structure when adding V1.5 admin routes.
- Prefer existing utility/component classes in `index.css` (buttons, cards used for *interactive* panels, tables, forms, toasts).
- Dense data UIs (uploads, traffic, vouchers, accounting) stay table/list first — not marketing landings.
- Customer/portal surfaces may be simpler, but still use the same token set.

## Do

1. Read nearby components before inventing new patterns.
2. Reuse primary/surface/status tokens via Tailwind theme (`bg-primary-600`, `text-surface-900`, etc.).
3. Match spacing, radius, and motion already in `index.css` (`fadeIn`, subtle transitions).
4. Keep forms accessible: labels, focus rings, clear error states (`danger`).
5. On branded *marketing* pages only, follow the user’s global frontend design rules; for console/app UI, **preserve V1.00**.

## Don’t

- Don’t introduce dark mode unless asked.
- Don’t put Ruijie/Paystack **secrets** in frontend env (`VITE_*` is public).
- Don’t wrap every section in card chrome — cards only when they aid interaction (existing V1.00 admin tables are fine).
- Don’t add emoji decoration or glow/neon aesthetics.
- Don’t replace DM Sans / indigo without an explicit design change request.

## Dual SPA note

Architecture plans dual customer/admin SPAs. Until split, keep one `frontend` app and **shared tokens**. If/when apps fork, copy `index.css` `@theme` verbatim as the shared design kernel.

## Quick checklist

- [ ] Uses existing `@theme` colors/fonts
- [ ] Fits Sidebar/Header density for admin, or calm portal for customer
- [ ] Light theme only
- [ ] No new secret env vars in Vite
- [ ] Mobile-usable for primary flows (login, purchase, status)
