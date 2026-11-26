# Gemini for assets, and open building blocks for the map UI

*Researched 26 November 2026 by a read-only agent from Google's own documentation and terms and
from each project's licence file. Many Google pages carry no date. "Not verified" means exactly
that. Nothing here was tested by generating an image.*

## A. What a Gemini Pro (Google AI Pro) subscription can produce

| Question | Finding | Source |
|---|---|---|
| Image models | "Nano Banana" now names several Gemini image models: 2.1 (newest, model card 6 Oct 2026), 2, Pro, 2 Lite. Imagen is shut down. Which one the app uses by default on AI Pro is **not verified** (Google's marketing and help pages disagree) | deepmind.google/models/model-cards/nano-banana-2-1/ ; support.google.com/gemini/answer/14286560 |
| Output | Raster only (PNG or JPEG). 2K stated for the app; 4K confirmed only through the API | aistudio.google.com/docs/image-generation |
| Transparent background | **No real alpha channel.** A request for "transparent" tends to draw a checkerboard | Google forum thread, Dec 2025; inferred, no official statement |
| Vector / SVG | Image models: no. The **text** models write SVG as code, which suits a logo mark, icons and diagrams | Google's Gemini 3.1 Pro post |
| A consistent set | Up to 14 reference images; consistency "not always perfect" by the model card's own account | model card |
| Text in images | Supported; small text is a stated weakness, and left/right placement can be confused | model card |
| Editing | Add, remove, change only one thing, combine images | docs |
| Video and loops | Short clips (3–10 s) on a paid plan; looping GIFs of about 3 s in some countries including the US and UK | support.google.com/gemini/answer/16126339 |
| Limits | No published per-day count: one compute pool refreshing every 5 hours up to a weekly cap; AI Pro gets 4× the standard | support.google.com/gemini/answer/16275805 |
| API | **Billed separately; no free tier for image models.** About $0.03–0.13 an image by model and size. AI Pro includes $10 a month of developer credits, claimable in AI Studio with Cloud billing and a $5 prepayment | aistudio.google.com/docs/pricing ; developers.google.com/profile/help/benefits |

**Terms.** Google's Terms of Service (effective 30 July 2026): "Google won't claim ownership over
that content." They prohibit using output to develop machine-learning models and "misleading
others into thinking that generative AI content was created by a human." Nothing found forbids
commercial use of the images; no consumer-app clause explicitly granting it was found either.
Whether AI-generated images can be copyrighted at all was **not researched**, and it matters if
the repository is made public under a licence.

**Watermarks.** Every generated image carries an invisible SynthID watermark, which cannot be
switched off. A visible mark can reportedly be turned off through a "Media Watermark" setting
since August 2026; whether that setting is available to AI Pro in the Gemini app is **not
verified**.

## B. Known weaknesses and the workaround for each

| Weakness | Workaround |
|---|---|
| Exact hex colours drift | Recolour to the palette afterwards; never rely on the model for a colour that must be exact |
| Small or exact text | Leave text out of the image; set it in HTML or SVG with real fonts. Build the social image from an HTML template with the art as a background |
| No transparency | Generate on one flat background colour and key it out, or run background removal |
| No vector output | Trace a large flat image with VTracer (MIT) and clean with SVGO (MIT); or have the text model write the SVG |
| Pixel-precise interface icons | Use an icon library. Use Gemini only for the app-icon concept, then redraw or trace it and hand-tune the small sizes |

Google's prompting advice: full sentences, not keyword lists; say what the image is for; describe
what should be there rather than what should not ("an empty street", not "no cars"); exact text
in quotes; give each reference image a role; edit an image rather than regenerate; colours as hex
values, checked afterwards. Sources: aistudio.google.com/docs/image-generation;
cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-nano-banana
(5 Mar 2026).

## C. Open building blocks (licences read from each project's licence file, 26 Nov 2026)

**Basemaps**

| Source | Key and limits | Attribution | Commercial use |
|---|---|---|---|
| OpenFreeMap (openfreemap.org) | No key, no view limit; styles Liberty, Bright, Positron, Dark | "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" | Yes |
| Protomaps basemaps + PMTiles | Self-host a downloaded file: works offline, which suits a local-first app | Credit OpenStreetMap (data ODbL; style CC0; code BSD-3) | Yes when self-hosted |
| CARTO Positron / Dark Matter | A key is now required; free tiers by request count | "© OpenStreetMap contributors, © CARTO" | Within the free tier |
| Stadia | Free tier is non-commercial only | "© Stadia Maps © OpenMapTiles © OpenStreetMap" | Paid plan only |

**Colour schemes for data:** ColorBrewer (Apache-2.0); viridis family (CC0); Crameri scientific
colour maps (MIT, made for colour-blind readers and greyscale); CARTOColors (CC BY 4.0, needs
attribution); Joshua Stevens' bivariate schemes, which the Shrines viewer uses (no formal
licence, "free to use").

**Icons:** Lucide (ISC), Phosphor (MIT), Tabler (MIT), Material Symbols (Apache-2.0).

**Components for a dense React app:** Radix Primitives (MIT), shadcn/ui (MIT), React Aria
(Apache-2.0, strongest accessibility, includes a keyboard-navigable table), Mantine (MIT).

**Fonts:** Inter, IBM Plex, Source Sans, Source Serif, JetBrains Mono: all OFL-1.1, which allows
bundling. That each has tabular figures was not checked.

**Charts:** Observable Plot (ISC; concise coefficient and scatter plots), visx (MIT), ECharts
(Apache-2.0), Vega-Lite (BSD-3; has an error-bar mark).

MapLibre GL JS is BSD-3; deck.gl is MIT.
