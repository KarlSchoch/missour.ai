# Shared frontend implementation guide

## Page contract

All pages extend `transcription/base.html`. It owns the header, main landmark,
header offset and full available content width. `style.css` owns the shared
1rem horizontal content gutters, matching the header inset.
Feature roots must not add another page gutter. `style.css` owns the shared h1
size, line height, margins and color, and header typography from the first paint;
do not depend on React's global CSS to size the header. The root reserves vertical scrollbar space so menu
positions do not shift between long and short pages. Browser tests delay React
stylesheets to verify the header stays stable while those styles load.
React renders inside the content block, with no second page shell.
Do not add top padding, horizontal page padding or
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

## Navigation and ingest conventions

The selected header section has a Gold Wheat (`#D4AF37`) background, white text,
rounded corners and no underline. Unselected links use gold text on hover;
hovering the selected link lightens its background to `#e6c65c`, retaining white
text. Preserve visible keyboard focus. Desktop menu items use a `.5rem` gap;
the mobile menu uses vertical spacing. Ingest Artifact and Log Out must have
at least 4px of visible separation in the browser checks.

Use `aria-current="page"` on the selected section in both responsive menus.
Both ingest forms and the legacy upload route belong to Ingest Artifact;
transcript details belong to Transcripts. Selection must not change dimensions.

Ingest source links look like attached tabs: the selected white tab joins the
bordered white form panel, has a blue top accent, and the inactive tab is shaded.
These links navigate between Django forms, so retain link semantics rather than
adding ARIA tab roles without the corresponding keyboard and panel behavior.

## Lessons and regression coverage

`frontend/e2e/layout.spec.js` is the regression entry point. Keep this mapping
current as implementation expectations change:

| Observed issue | Implementation rule | Regression evidence |
| --- | --- | --- |
| Local navigation covered the main menu | Scope fixed navigation rules to `header nav` | Header visibility, source-switch position and screenshots |
| Pages had inconsistent widths and title positions | Shared full-width shell, one h1, no extra root padding | Cross-page title geometry and content-width assertions |
| Content touched the screen edge | Shared 1rem horizontal gutters | Explicit gutter and title-inset assertions |
| Header jumped as React loaded | Initial CSS owns header fonts, margins, line heights and buttons | Delay React CSS and compare header/control positions, sizes and fonts before/after |
| Long pages shifted the menu sideways | Reserve vertical scrollbar space at the root | Header viewport-edge and cross-page checks |
| Selection looked like hover or touched Log Out | Distinct selected style and menu spacing | Active label, white text, gold background, no underline and separation assertions; screenshots cover appearance |
| Source controls felt detached from forms | Attached-tab form panel | Source selection/form checks plus screenshots of both forms |
| Headed screenshots differed from headless | Fix test-browser display scaling at 1x | Shared baseline comparisons; investigate environment before accepting visual changes |

For each newly discovered issue: reproduce it, identify the cause, add a focused
assertion that would catch it, implement the fix, and update the applicable rule
here. If a case is covered only by screenshots, say so rather than claiming a
specific geometry or behavior assertion exists. Prefer measurable assertions
for layout invariants and screenshots for broader visual appearance.

Before completing a UI change, run applicable unit/backend checks and browser
checks, inspect desktop/mobile images, and report actual results and limitations.
Do not hide failures by loosening tolerances or replacing baselines before
establishing their cause. New pages belong in the page matrix; new conventions
belong in both this guide and relevant tests. Existing guidance is a maintained
default, not a reason to ignore a new user-approved design change.

## Stylesheet refresh and troubleshooting

Shared and ingest stylesheet links currently use explicit `?v=` versions in
their Django templates. Increment the relevant version when changing styles so
normal reloads fetch the new asset. For production, follow the build/static-file
deployment procedure as well; a query string cannot update an old deployed file.
If changes do not appear, verify the actual served CSS response and page link
before assuming browser cache. A hard reload is a diagnostic, not the permanent
delivery mechanism. If hashed static assets replace these versions later,
update this guidance to match.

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
The clock is fixed for deterministic usage dates. This checks real Django HTML,
built React components and local APIs, but not production web-font loading,
live model behavior, broker transport or a deployed server. Make a separate
manual check when a change depends on those integrations. Desktop/mobile here
means two Chromium viewport sizes, not every browser or physical mobile device.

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

Run `scripts/test-all.ps1` for frontend, backend (including live YouTube)
and layout tests. Use `scripts/test-ui.ps1` for layout checks alone.
When adding a top-level page, extend the page matrix and screenshots.

## Transcription and billing

Run `npm run test:billing` from `frontend` separately. The billing config
selects `e2e/billing` on port 8766. The layout config uses port 8765.
See the [test matrix](YouTubeLiveTests.md) for RabbitMQ and live checks.

- Verify free captions as the transcript owner. The organization-wide
  usage filter lists users with events, so a user with only free captions
  may be absent.
- When checking a pending save in a second tab, close the usage tab before
  releasing the save. Tabs share notification state and either can display
  the completion toast.
- Check both the saved transcript and the Usage page. A completed job may
  still be waiting for confirmation of the final credit count.
