# npm audit of the map's runtime dependencies: the 13 findings, triaged (PLAN_1_0 F9)

*26 December 2026, on `web/package-lock.json` at 158bac5 (installed with `npm ci` in a copy), `npm audit --omit=dev`:
13 findings, 4 moderate and 9 high, none critical. Every one of them comes from three advisories in three packages:
the other ten findings are the packages that depend on those three. None of the three reaches the built map: two are
in code the bundler leaves out, and the third is never called in the way the advisory needs. Nothing was upgraded,
because each fix npm offers is a major version (deck.gl 10, or Monaco 0.53, which is older than the one used), and
F9 does not take a deck.gl major without Rauf (it re-runs every map check). `npm audit` has no ignore list, so CI
compares the audit with this record (`tools/ci/audit_compare.cjs`): red when the high or critical count rises above
the line below, or a high or critical package, or an advisory (GHSA id) against one, is not named here.*

```
audit-baseline: critical=0 high=9 moderate=4
```

## The three advisories

| Advisory | Package, version held | What it is | Why it does not reach the map |
|---|---|---|---|
| GHSA-qm7q-q8h9-jg8q, GHSA-hrxw-jjj6-2g2j (high) | `dompurify` 3.4.17, through `monaco-editor` 0.58.0 | With `SAFE_FOR_TEMPLATES` set, template expressions can reassemble when the sanitized output is parsed again | Monaco does not import the npm package: it bundles its own copy (`monaco-editor/esm/vs/base/browser/dompurify/dompurify.js`, also 3.4.17, imported by `domSanitize.js`), and no Monaco file outside that copy sets `SAFE_FOR_TEMPLATES` (`grep -rn SAFE_FOR_TEMPLATES esm/vs` finds it only inside the copy). The option the advisories need is never on. Monaco is loaded only in the Code view (`web/src/Code.tsx`); the code it shows is the project's own files |
| GHSA-px8p-9vwx-vf98 (moderate) | `fflate` 0.7.4, through `@loaders.gl/compression` 4.5.5, from `@loaders.gl/3d-tiles` and `@loaders.gl/zip`, from `@deck.gl/geo-layers` 9.4.2 | `unzipSync` can loop forever on a malformed ZIP64 archive | Anora imports one thing from `@deck.gl/geo-layers`: `H3HexagonLayer` (`web/src/MapView.tsx:40`). The 3D tiles, zip and compression loaders are not in `web/dist`: `fflate`, `unzipSync`, `ZipLoader`, `Tile3DLayer`, `3DTILES` and `zip64` occur in no built file |
| GHSA-w3rx-r6r6-pgpr (high) | `image-size` 0.7.4, through `texture-compressor` 1.0.2, from `@loaders.gl/textures` (4.5.5 and 4.4.5), from `@loaders.gl/gltf` and `@luma.gl/gltf`, from `@deck.gl/mesh-layers` and `@deck.gl/geo-layers` | The ICNS parser can loop forever on a crafted file | The same: no glTF, mesh or texture code is built (`glTF`, `KHR_texture_basisu`, `ScenegraphLayer`, `SimpleMeshLayer`, `texture-compressor` occur in no built file; the one `ICNS` in `html.worker-*.js` is Monaco's HTML completion text). `texture-compressor` is a Node tool that reads image files; the map reads none |

## The 13 findings, each with the path that shows it

| Severity | Package | Range flagged | Comes from | Recorded as |
|---|---|---|---|---|
| high | `dompurify` | <=3.4.18 | `monaco-editor` 0.58.0 | unreachable (above) |
| moderate | `monaco-editor` | >=0.54.0-dev-20250909 | its `dompurify` | unreachable (above) |
| moderate | `fflate` | 0.7.0 - 0.7.4 | `@loaders.gl/compression` | unreachable, not built |
| moderate | `@loaders.gl/compression` | 4.0.0-alpha.1 - 5.0.0-rc.2 | `fflate` | unreachable, not built |
| moderate | `@loaders.gl/zip` | >=4.0.0-alpha.1 | `@loaders.gl/compression` | unreachable, not built |
| high | `@loaders.gl/3d-tiles` | >=3.1.0-alpha.1 | `@loaders.gl/compression`, `@loaders.gl/gltf`, `@loaders.gl/zip` | unreachable, not built |
| high | `image-size` | 0.6.3 - 2.0.2 | `texture-compressor` | unreachable, not built |
| high | `texture-compressor` | >=0.3.1 | `image-size` | unreachable, not built |
| high | `@loaders.gl/textures` | * | `texture-compressor` | unreachable, not built |
| high | `@loaders.gl/gltf` | >=3.1.0-alpha.1 | `@loaders.gl/textures` | unreachable, not built |
| high | `@luma.gl/gltf` | <=10.0.0-alpha.4 | `@loaders.gl/gltf`, `@loaders.gl/textures` | unreachable, not built |
| high | `@deck.gl/mesh-layers` | 8.6.6 - 9.4.3 | `@loaders.gl/gltf`, `@luma.gl/gltf` | unreachable, not built |
| high | `@deck.gl/geo-layers` | 8.10.0-alpha.1 - 9.4.3 | `@deck.gl/mesh-layers`, `@loaders.gl/3d-tiles`, `@luma.gl/gltf` | only `H3HexagonLayer` is built; none of the flagged code |

The strings were searched in `web/dist/assets/*.js` after `npm run build` at 158bac5; repeat with
`grep -l -- STRING web/dist/assets/*.js` after any upgrade of deck.gl, loaders.gl or Monaco.

## What would remove them

- deck.gl 10 (`@deck.gl/geo-layers` 10.0.0, the latest on npm on 26 December): clears the eleven loaders.gl and deck.gl
  findings. A major upgrade: every map check re-runs on it (Rauf before).
- A Monaco release whose bundled DOMPurify is 3.4.19 or later (0.59 is in development builds): clears the two
  DOMPurify findings. An npm `overrides` entry would not, because Monaco builds its own copy, not the package.
- An npm `overrides` for `fflate` or `image-size` would silence the audit without changing the built map, and
  would run loaders.gl against versions it was not released with; not done.

When a fix lands, lower the baseline line in the same commit.
