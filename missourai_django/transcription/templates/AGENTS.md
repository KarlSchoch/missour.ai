# Template UI rules

Read `../../../planning/FrontendImplementationGuide.md` before UI changes.
Extend `transcription/base.html` and reuse the shared page shell. React mounts
belong inside its content block; do not reproduce header or page spacing.
Use one h1, labeled controls and scoped feature styles. Preserve CSRF, bound
forms, errors and existing endpoints. Run browser layout checks for template
layout/navigation changes, in addition to appropriate Django tests.
