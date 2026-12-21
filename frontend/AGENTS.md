# Frontend implementation and validation

Read `../planning/FrontendImplementationGuide.md` before UI changes. The shared
page shell is the Django base template and its `style.css`, including for React
mounts. Do not add page-specific width caps, horizontal gutters or top padding.
Use one h1 with the shared title styles. Scope CSS to the feature; never style
bare nav, button, h1 or other global elements in a feature stylesheet.

For layout or navigation changes, run `scripts/test-ui.ps1` from the repo root
alongside appropriate unit tests. Inspect screenshots in desktop and mobile
projects. Never update screenshot baselines solely to make a failure pass.
Report what ran and any unverified browser or platform limitations.

When resolving a new UI regression, update the guide's lessons/coverage table
and add a focused browser assertion for the reproduced failure where practical.
Maintain shared header sizing from first paint, 1rem page gutters, selected/hover
navigation conventions and stylesheet refresh behavior. Do not rely only on
screenshots for measurable layout invariants. Follow the guide's completion
workflow and report remaining gaps explicitly.
