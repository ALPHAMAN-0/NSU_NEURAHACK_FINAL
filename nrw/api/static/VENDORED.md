# Vendored static files

These files are committed so the operator UI works with no network at run time (OPS-03).
They were downloaded once on 2026-12-04, and nothing is fetched from a CDN when the app runs.

| File | Source | Version | Licence | SHA-256 |
|---|---|---|---|---|
| `htmx.min.js` | `htmx.org` npm package, `dist/htmx.min.js` (unpkg and jsdelivr copies matched) | 2.0.4 | 0BSD | `e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447` |
| `fonts/noto-sans-bengali-bengali-400-normal.woff2` | `@fontsource/noto-sans-bengali` npm package (Bengali subset) | 5.1.1 | SIL OFL 1.1 (`fonts/OFL.txt`) | `2ce384d15dc802173341b593e2d3a36fb54139944f5a93533f0132f5c84241a6` |
| `fonts/noto-sans-bengali-bengali-700-normal.woff2` | same package | 5.1.1 | SIL OFL 1.1 (`fonts/OFL.txt`) | `6008a24f25310a5c0884a84a1dbd884cb08206761edd86bf69b3c03c2c35ea75` |

`app.css` and `app.js` are our own files.
