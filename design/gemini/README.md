# Gemini asset prompts for Anora

Prompts to paste into the Gemini app (your Google AI Pro subscription) to make Anora's visual
assets. Nothing here calls an API or costs anything beyond the subscription.

**Status, 26 November 2026: drafted, none run.** No image exists yet, and the visual direction in
`00_style_block.md` is a proposal that Rauf has not approved. Step 1 below exists so that the
direction is chosen by looking at three options, not by reading about them.

## What Gemini is used for, and what it is not

| Asset | Made with | Why |
|---|---|---|
| Illustrations: empty states, the first-run picture, the artwork behind the social image | Gemini image model | What it is good at |
| App icon and logo mark | Gemini for the **concept**, then SVG written as code (`06`) or traced, then tuned by hand | Image models give raster only, drift on exact colours, and cannot hit a pixel grid |
| Interface icons (buttons, menus) | An icon library (Lucide), not Gemini | Consistency and crispness at 16–24 px |
| Any text | Real fonts in HTML or SVG, never inside a generated image | Small text is a stated weakness of the model |
| Map colours | ColorBrewer / viridis / Crameri schemes, never generated | Data colours must be exact and tested for colour-blind readers |

The facts behind this table, with sources, are in `docs/findings/gemini_and_map_resources.md`.

## How to run it

1. **Choose a direction.** Run `01_directions.md`. It produces the same app-icon idea in three
   visual directions. Pick one (or reject all three and say why).
2. **Fix the style block.** Edit `00_style_block.md` to the chosen direction. From then on the
   block is pasted **unchanged** at the top of every prompt: that is what keeps the set
   consistent.
3. **Make the anchor image.** Run `02_app_icon.md` until one result is right. Save it as
   `out/anchor.png`.
4. **Make everything else from the anchor.** For `03`–`05`, attach `out/anchor.png` and say
   "match the visual style of the attached image". Change one thing at a time by asking for an
   edit; do not start over.
5. **Vector work.** `06_svg_as_code.md` is for the Gemini *text* model (not image generation): it
   returns SVG code to save as a file.
6. **Record every file you keep** in `out/LOG.md`: which prompt, which model the app said it
   used, the date, and what was done to it afterwards.

## Rules for every prompt

- Full sentences. Say what the image is for and where it will appear.
- Describe what should be in the picture, not what should be absent.
- State the aspect ratio in words ("a 16:9 landscape image").
- Colours as hex values, then **check them**: the model drifts. Anything that must be an exact
  colour is recoloured afterwards.
- No text in images. Where a prompt needs words, they are added later with real fonts.
- No transparent backgrounds: ask for one flat background colour, and remove it afterwards.
- One change per follow-up message.

## After generation

| Need | Tool | Note |
|---|---|---|
| Remove the background | Any background remover, or key out the flat colour | Gemini has no real transparency |
| Raster to vector | VTracer (MIT), then SVGO (MIT) to clean | Works best on flat, few-colour art |
| Exact palette | Recolour in an editor to the hex values in `00_style_block.md` | |
| Icon sizes | Export 16, 32, 48, 180, 192, 512 px from the final SVG; adjust 16 and 32 by hand | |

## Things to know before publishing anything

- Every Gemini image carries an invisible SynthID watermark that cannot be removed. A visible
  mark can reportedly be switched off in settings; whether that applies to your plan in the
  Gemini app is not verified. Check the corner of each image.
- Google's terms say it does not claim ownership of what you generate, and forbid presenting
  AI-made content as made by a person. Whether AI-generated images can be copyrighted was not
  researched: if the repository becomes public, decide how these files are licensed first.
- Do not paste research data, unpublished findings or anything from the Shrines archive into a
  prompt.
