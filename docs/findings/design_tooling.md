# Claude Code tooling for Anora's front end and assets

*Researched 26 November 2026 by a read-only agent: every item's repository or official page was
fetched that day; nothing was installed. Star counts were read through a page summary and are
approximate. "Not verified" means exactly that. Third-party skills and plugins run with the
user's permissions, so installing any of them is Rauf's decision, not an agent's.*

## Already available in Rauf's Claude Code (nothing to install)

| Tool | Use for Anora |
|---|---|
| `frontend-design` (Anthropic, Apache-2.0) | Design direction before building: subject, audience, named colour tokens; focus states, reduced motion, contrast. Leans towards marketing pages, so point it at panels and tables explicitly |
| `design` plugin (Anthropic, Apache-2.0): critique, accessibility review (WCAG 2.1 AA), design-system audit, UX copy, handoff | The council's review lenses, from screenshots or code |
| `dataviz` skill and `data` plugin | Chart colour formulas with a validator, light and dark themes: the regression cards and charts |
| `canvas-design`, `theme-factory` | Static visuals and themes |

## Shortlist of things to add

| # | Tool | What it gives | Install (as its README states) | Licence | Verdict and risk |
|---|---|---|---|---|---|
| 1 | Playwright MCP, Microsoft — github.com/microsoft/playwright-mcp | Claude drives a real browser and takes screenshots at any width, in Chromium, Firefox and WebKit. The map canvas is not in the accessibility tree, so map checks use screenshots | `claude mcp add playwright npx @playwright/mcp@latest` | Apache-2.0 | **Recommend.** Local only. Pin a version for reproducibility |
| 2 | Chrome DevTools MCP, Google — github.com/ChromeDevTools/chrome-devtools-mcp | Performance traces, console and network: matters for WebGL and deck.gl frame time | `/plugin marketplace add ChromeDevTools/chrome-devtools-mcp`, then `/plugin install chrome-devtools-mcp@chrome-devtools-plugins` | Apache-2.0 | **Recommend, with opt-outs.** By default it sends usage statistics to Google and can send trace URLs to the CrUX API: run with `--no-usage-statistics --no-performance-crux` |
| 3 | Vercel web-design-guidelines — github.com/vercel-labs/agent-skills | A review of UI code against 100+ concrete rules (accessibility, focus, forms, typography); reads a bundled, pinned rules file, no network | Copy the skill folder into `.claude/skills/` (avoids the third-party `npx skills` installer) | MIT | **Recommend** as a mechanical lint lens. Skip its Next.js and deploy skills |
| 4 | Mapbox agent skills: only `mapbox-cartography`, `mapbox-data-visualization-patterns`, `mapbox-maplibre-migration` — github.com/mapbox/mapbox-agent-skills | The closest maintained cartography guidance for MapLibre: colour, hierarchy, map typography, choropleth expressions | Copy those three skill folders (the full plugin adds Mapbox-service skills Anora does not need) | MIT | **Consider.** Examples are written for Mapbox: check each expression exists in MapLibre |
| 5 | AccessLint skills — github.com/AccessLint/skills | WCAG 2.2 A/AA scan, audit, fix, diff, with a local server | `claude plugin marketplace add accesslint/skills`, then `claude plugin install accesslint@accesslint` | MIT | **Consider.** Quiet since August 2026. Simpler and fully local: `@axe-core/playwright` inside Playwright tests |
| 6 | Impeccable — github.com/pbakaus/impeccable | Named polish commands and a rule-based "AI slop" detector | `/plugin marketplace add pbakaus/impeccable` | Apache-2.0 | **Consider with care: highest risk here.** Its installer can add a hook that scans every edited UI file, downloads a binary on first edit, fetches from its own site when starting a design, and its "Live/Apply" mode may run the CLI with approvals off. If tried: plugin route, no hook, never Live/Apply |
| 7 | shinpr/mcp-image — github.com/shinpr/mcp-image | Image generation and editing through Gemini from inside Claude Code | `claude mcp add mcp-image --env GEMINI_API_KEY=… -- npx -y mcp-image` | MIT | **Consider, probably not needed.** Needs a Gemini **API key**, billed separately: nothing found says a Gemini Pro subscription includes API image credits (not verified). Single maintainer holding your key. The prompts folder (`design/gemini/`) uses the Gemini app instead |
| 8 | Logo and favicon skills: neonwatty/logo-designer-skill; `design-assets` in jezweb/claude-skills | SVG logo concepts; favicon and icon-set generation | Clone into `.claude/skills/`; or `/plugin marketplace add jezweb/claude-skills` | MIT | **Consider, read first.** Single-maintainer, scripts not inspected |

**Avoid for now:** the Figma MCP. A free Figma account gets 6 (or 20; Figma's own pages disagree)
tool calls a month; real use needs a paid seat. Only worth it if Anora's design lives in Figma.

**For UI icons:** use a maintained icon library directly (for example `lucide-react`) rather than
any icon-generating tool.

## Looked for and not found

- A maintained skill or server for ColorBrewer, scientific colour maps or bivariate palettes. Use
  `d3-scale-chromatic` (which carries the ColorBrewer schemes) with the `dataviz` validator.
- A deck.gl skill, and a skill on choropleth classification (quantile, Jenks).
- A first-party Google image-generation server for Claude Code.
- An open, local visual-regression server: Playwright Test's `toHaveScreenshot()` is the tool.

## Not verified

Last-commit dates of several repositories; a licence for OpenAI's
`geospatial-and-cartographic-visualization` skill (conceptually the best cartography match found,
so it may be read but must not be copied into this repository); whether the Deque Axe server
uploads page content; whether a Gemini Pro subscription includes any API image allowance; the
current Gemini API image price.
