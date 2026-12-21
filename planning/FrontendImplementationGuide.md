# Shared frontend implementation guide

## Page contract

All pages extend `transcription/base.html`. It owns the header, main landmark,
header offset and full available content width. `style.css` owns the shared
1rem horizontal content gutters, matching the header inset.
Feature roots must not add another page gutter. `style.css` owns the shared h1
size, line height, margins and color, and header typography from the first paint;
do not depend on React's global
CSS to size the header. The root reserves vertical scrollbar space so menu
positions do not shift between long and short pages. Browser tests delay React
stylesheets to verify the header stays stable while those styles load.
React renders inside the content block,
with no second page shell. Do not add top padding, horizontal page padding or
max-width to individual roots. Use one h1 per page, including React pages.
Put spacing between sections inside the page, rather than on its root.

Usage demonstrates scoped React styling and local navigation; Ingest Artifact
demonstrates shared Django form layouts with React sections. Both use the same
page contract as Transcripts and Topics. Keep native form validation, server
validation errors, CSRF tokens and field values on unsuccessful submissions.

## CSS and accessibility

Scope feature rules beneath a feature class. Only the shared stylesheet may
style global elements. Header rules must target `header nav`, never all navs:
local navigation must remain in normal flow. Keep focus indicators visible,
use real labels and buttons, and indicate the active source with aria-current.
Navigation links that load pages are links, not ARIA tabs. Check 390px and
1440px widths; there must be no page-level horizontal overflow. Wide tables
should scroll inside their own container. Do not assume React isolates CSS.

## Validation commands

Install dependencies and Chromium once (from `frontend`):

```powershell
npm.cmd install
npx.cmd playwright install chromium
```

From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-ui.ps1
```

Use `-Headed` to watch. This builds Vite assets and starts a disposable Django
server on port 8765 using a temporary SQLite database and fixed fixture user.
It does not use the normal application database or require Docker, a broker,
API keys, YouTube or paid model calls. Poetry dependencies must be installed.
Port 8765 must be free. External fonts are blocked for stable screenshots.

Checks cover title alignment and width, header visibility, mobile navigation,
local source navigation, overflow, form switching and invalid submissions.
Screenshots cover Usage, Topics, Transcripts and both ingest forms at both
viewports. Traces and actual/diff images are in `frontend/test-results`.

For intentional visual changes, generate candidate baselines:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-ui.ps1 -UpdateSnapshots
```

Inspect each image and diff before accepting/committing it, then rerun without
the update flag. Baselines are platform specific; compare using the same OS,
Chromium version and fonts. Never accept changed geometry just because a new
screenshot can be generated. Keep baseline images tracked in Git.
The Chromium test launch fixes display scaling at 1x so headed runs on scaled
Windows displays use the same native-control geometry as headless baselines.

Run `scripts/test-all.ps1` for frontend, backend (including live YouTube) and
browser tests, or use `scripts/test-ui.ps1` for only the browser checks.
When adding a top-level page, extend the browser page matrix and screenshots.
When changing behavior, add meaningful component/backend tests as appropriate.
