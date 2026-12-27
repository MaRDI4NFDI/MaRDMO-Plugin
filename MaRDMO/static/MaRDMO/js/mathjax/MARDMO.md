# MathJax in MaRDMO

MathJax 3.0.0 (`package.json`), trimmed to what MaRDMO loads (from 23 MB to 8 MB):

| Kept | Loaded by |
|---|---|
| `es5/tex-svg.js` | everything: the preview (`MaRDMO/preview.html`), the formulas in the questionnaire (`MaRDMO/js/math-preview.js`), the import summary (`MaRDMO/import_summary.html`) and the result page of the export (`MaRDMO/export_result.html`) |
| `es5/input/tex/extensions/` | on demand: TeX extensions are loaded when a formula uses them (`\cancel`, `\ce`, `\boldsymbol`, ...) |
| `es5/a11y/`, `es5/sre/` | when a user turns on the explorer or speech in MathJax's context menu (screen readers) |

One component only: RDMO 3 shows the questionnaire, the preview and the import summary on one page
without loading it again, so they share one MathJax, loaded by whichever comes first
(`MaRDMO/partials/_mathjax_load.html`).  The import summary's graph needs SVG output.

Removed: the other combined components (`tex-mml-chtml` with its HTML output and fonts, since 0.9.0; `tex-chtml*`, `tex-svg-full`, `tex-mml-svg`, `mml-*`), the
single components (`core`, `loader`, `startup`, `input/*.js`, `output/*.js`, `ui`, `adaptors`),
`node-main.js`, `latest.js` and the SVG fonts as files.  What a page requests was recorded in a
browser (the component, a formula with extensions, the explorer turned on); nothing removed was
requested.  When MathJax is updated, keep the same parts of the new version and check it the same way.
