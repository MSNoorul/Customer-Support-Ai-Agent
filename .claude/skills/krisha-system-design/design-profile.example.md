# Design profile — <project name>

Read by the `ui-design` and `system-design` skills. Copy to
`<project>/.claude/design-profile.md` and fill in; delete sections that don't apply.

## Surfaces
| Surface | Path | Notes |
|---|---|---|
| web | `apps/web` | Next.js dashboard |
| mobile | `apps/mobile` | Expo app |
Out of scope: marketing site.

## Tokens
| Surface | Token source | Fonts | Themes | Traps |
|---|---|---|---|---|
| web | `apps/web/app/globals.css` (`:root`, `.dark`) | Inter via `next/font` | light, dark | |
| mobile | `apps/mobile/src/theme/colors.ts` | `useFonts` in `app/_layout.tsx` | light | |

## Screens
- web: `apps/web/app/`, shell in `apps/web/components/layout/`
- mobile: `apps/mobile/app/`, components in `apps/mobile/src/components/`

## Data
- Types: `src/types/`, `prisma/schema.prisma`
- Domain docs: `docs/architecture.md`

## Mockups
Frames: mobile 390×844, web 1440×900. Locale en-IN, currency ₹, timezone Asia/Kolkata.

## Reading list
- `docs/architecture.md` — always §Overview; §Data model for schema changes

## Architecture rules
- e.g. one database; each module owns its tables; no service-to-service HTTP

## Hot zones
| Area | Extra step |
|---|---|
| Payments | Cover webhook retries and duplicate callbacks |
| Migrations on tables with prod rows | Query violating rows; backfill in the same migration |

## Patterns
| Need | Reuse | Where |
|---|---|---|
| Retry async work | job queue | `src/jobs/` |

## Review checklist
- e.g. tests per criterion, auth on every route, inputs validated

## Self-check
- e.g. config keys exist in every environment

## Environments
local, staging, prod

## Store
Design folder: `docs/design/` · Committed: no · Issues: GitHub (`gh`)
