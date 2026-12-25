# Template UI rules

Read `../../../planning/FrontendImplementationGuide.md` before UI changes.
Extend `transcription/base.html` and reuse the shared page shell. React mounts
belong inside its content block; do not reproduce header or page spacing.
Use one h1, labeled controls and scoped feature styles. Preserve CSRF, bound
forms, errors and existing endpoints. Run browser layout checks for template
layout/navigation changes, in addition to appropriate Django tests.

Capture newly diagnosed UI failures in the frontend guide's lessons/coverage
table and add an appropriate regression assertion. Shared header styles must
exist before React CSS loads. Keep selected navigation, page gutters and asset
versioning consistent with the guide; do not duplicate those rules per page.
