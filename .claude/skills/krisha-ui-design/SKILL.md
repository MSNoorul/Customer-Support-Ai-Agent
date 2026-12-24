---
name: krisha-ui-design
description: >-
  Design a screen, flow or component for the AI Customer Support Agent (customer chat, ops dashboard) as one self-contained HTML mockup built from the project's design tokens and real data types (OpenAPI contract, migrations): classify, ground in the code, build and verify it renders, get the user's OK, then save it. Reads .claude/design-profile.md. Use for "design the X screen", "mock up Y", "prototype". NOT for implementing UI in code, and NOT for backend changes (see krisha-system-design).
argument-hint: '[surface and what to design — e.g. "mobile: earnings summary screen"]'
allowed-tools: Bash Read Write Edit Grep Glob AskUserQuestion Agent
---

# Design a Screen from the Real Code

Target: $ARGUMENTS

Turn a rough UI request into a token-exact HTML mockup of a real screen. Four
gates, in order — **never skip or reorder them**:

```
/krisha-ui-design "<what to design>"
   │
   ├─ Gate 0  classify   profile · surface · screen | flow | redesign | component · filename
   ├─ Gate 1  ground     token file · nearest existing screens · data types · constraints
   ├─ Gate 2  build      one self-contained HTML in the scratchpad → render → check every state/theme
   │                     ── user approves the design ──
   └─ Gate 3  save       checkpoint → copy to the profile's design folder → report
```

## The project profile

Per-project facts live in **`.claude/design-profile.md`** at the project root
(shared with the `krisha-system-design` skill). Read it first. It has these sections;
any missing one is discovered from the code:

| Section | Used in |
|---|---|
| `## Surfaces` — each surface (web app, mobile app, admin…), its path, and what is out of scope | Gate 0 |
| `## Tokens` — per surface: token file, fonts, themes, known token traps | Gate 1.1 |
| `## Screens` — per surface: where screens, shell/layout and shared components live | Gate 1.2 |
| `## Data` — where the types live (proto, OpenAPI, TS types, ORM models, DB schema) and domain docs | Gate 1.3 |
| `## Mockups` — frame size per surface, locale/currency/timezone for believable content | Gate 2.1 |
| `## Store` — design folder (default `docs/design/`), whether designs are committed (default no) | Gate 3 |

**No profile?** Discover the facts (Gate 1 reads them anyway): look for token
sources such as `tailwind.config.*`, `globals.css` / `*.css` with `:root`
variables, `theme.*`, `colors.*`, `tokens.*`, MUI/Chakra theme files, and
`useFonts` / `next/font` calls. Find screens under `app/`, `pages/`, `src/screens`,
`src/components`, and types under `proto/`, `openapi*`, `src/types`, `*.d.ts`,
`schema.prisma`, `models/`. After Gate 2, offer once to write what you found to
`.claude/design-profile.md` so the next run skips discovery, using the shape of
`.claude/skills/krisha-system-design/design-profile.example.md`.

Where the profile and this skill disagree, the profile wins. `CLAUDE.md` /
`AGENTS.md` win over both.

## Hard rules

1. Stage the HTML in the session **scratchpad**. It reaches the project only at
   Gate 3, after a yes. Never `git add` it unless the profile says designs are
   committed.
2. Never publish it to any host (Artifacts, gists, Drive) unless the user asks.
3. **Every colour comes from [frontend/palette.css](../../../frontend/palette.css)**,
   the one palette for every surface. Copy its `:root` block into the mockup as it
   is and use only `var(--…)`: no hex, `rgb()` or named colour anywhere else. Fonts and
   radii come from the same file. A token the design needs but the palette lacks
   is listed in the notes panel as "needs new token" and raised with the user, not invented.
4. **Every field shown comes from a real type.** Mock data uses real field
   names and enum values. A field the type lacks is flagged "needs new field".

---

## Gate 0: Classify

1. **Profile** — read `.claude/design-profile.md` if present.
2. **Surface** — one of the project's surfaces. A change on two surfaces gets
   one file per surface. Out of scope: say so.
3. **Task type** — `screen`, `flow` (several screens), `redesign` (read the
   current implementation first), or `component`.
4. If surface or task is ambiguous, ask once with AskUserQuestion.
5. **Filename** — `<surface>-<kebab-slug-max-40>-<stamp>.html`, stamp from
   `date +%Y%m%d-%H%M`. Shell variables do not survive between Bash calls:
   write the literal name into every later command. A revision of the same
   design in the same run reuses the filename.

## Gate 1: Ground the design in the real code

Read before drawing — never from memory. Issue 1.1–1.3 as one parallel batch.
If a file contradicts the profile, the file wins; tell the user.

### 1.1 Tokens and fonts

Read the surface's token source and re-check its known traps. Render every
theme it defines, and only those. Use its own status/severity scales for state,
never a new colour. Both surfaces
share `frontend/palette.css`; read it every time, including its usage comments.

### 1.2 Existing patterns

Read the screens and components closest to the request and the app shell
(navigation, header, sidebar). The design extends their real spacing, cards and
navigation; it does not restyle them by accident.

### 1.3 Data shapes and constraints

- The types the screen shows. Design every status the screen can show.
- The domain doc for this area — for a long doc, list its `##` headings and
  read only the relevant section.
- Live data: design loading, empty, error and stale states, not only the happy one.

Write two short lists for Gate 2: **tokens used** (token → value → file) and
**data shapes** (type.field per element).

## Gate 2: Build the mockup

The mockup is the product. Spend the effort here.

### 2.1 Specification

- **One self-contained `.html`**, a full `<!doctype html>` document that opens
  by double-click: no build step, no framework, no network beyond Google Fonts
  for the surface's own typefaces (with system fallbacks). Imagery is inline
  SVG or flat shapes — no photos, no base64 blobs. Under ~1 MB.
- **Tokens as CSS custom properties on `:root`, named as the code names them**,
  so an engineer maps them one to one. Dark values only if the surface has a
  dark theme.
- **Frame**: the profile's size, else mobile 390×844 (status bar, safe area,
  the app's real bottom nav) and web 1440×900 (the real shell).
- **Presenter toolbar outside the frame:** state switcher (Default · Loading ·
  Empty · Error · Offline for mobile, plus every domain status), theme toggle
  when there is more than one theme, step navigator for flows. States are real
  markup, not screenshots.
- **Two collapsible panels under the frame:** *Tokens used* and *Data shapes*,
  gaps called out.
- **Believable content** in the profile's locale, currency and timezone. No
  lorem ipsum, no real user data.
- **Accessibility:** body text ≥ 4.5:1 with the surface's own text tokens,
  touch targets ≥ 44px, status never carried by colour alone.
- Navigation is JS state, not page links; wrap any `localStorage` in try/catch.

### 2.2 Verify it renders — do not assume

Screenshot it headless and look at the image, for each state and theme that
matters:

```bash
CHROME="<chrome or msedge path>"   # Windows: /c/Program Files/Google/Chrome/Application/chrome.exe
"$CHROME" --headless=new --disable-gpu --hide-scrollbars --virtual-time-budget=8000 \
  --window-size=1600,1100 --screenshot="<scratchpad>/ui-check.png" "file:///<html path, forward slashes>"
```

First check that no colour bypasses the palette. Outside the copied `:root` block this prints nothing:

```bash
grep -nEi '#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(|oklch\(' "<html path>" | grep -vE '^[0-9]+:\s*--'
```

Check: fonts loaded, nothing clipped or overflowing, no console errors (open it
in a browser if unsure). Then show the user the full scratchpad path and a short
summary: states covered, tokens used, fields used, gaps ("needs new field X",
"no token for Y"). Iterate until they approve.

## Gate 3: Save

1. **Checkpoint** — AskUserQuestion: *"Save `<name>` to `<design folder>`?"* —
   **Save (recommended)** · **Keep in scratchpad only** · **Keep revising** ·
   **Cancel**. Saving over an existing file replaces it; say so.
2. **Save** — copy the file into the profile's design folder, `docs/design/` in
   the **main folder**, not the worktree (created if missing). `git add` only if the profile says
   designs are committed.
3. **Profile** — if there was no profile, offer once to write
   `.claude/design-profile.md` from what Gate 1 found.
4. **Report**, each claim labelled **verified** or **assumed**: surface, task
   type, the saved path, new or replaced, the gaps. Next step if they want it
   built: implement it, citing the design path in the issue or task.

## Gotchas

- **A colour picked by eye is close and wrong.** Copy the names and values from `frontend/palette.css`.
- **Tailwind projects:** the tokens are the theme config / CSS variables, not
  the utility class names. Map `bg-primary` back to its value.
- **Spaces in paths** (e.g. a Windows username): quote every path in Bash.
- **One design per surface** when a change spans two.

## Related

- `krisha-system-design` — the same approval gate for what's behind the screen; its
  review page can show this mockup behind a **System design | UI** switch.
