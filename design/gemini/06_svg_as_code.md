# Vector work: SVG written as code

For the Gemini **text** model, in an ordinary chat (not image generation). It returns SVG code;
save the code as the named file. This is how the logo mark and the documentation diagrams are
made, because image models cannot produce vectors or exact colours.

Open every file it gives you in a browser before keeping it. Check: it draws, the colours are
exactly the hex values asked for, and it contains no `<script>`, no external links or fonts, and
no embedded raster image.

## The logo mark — `out/mark.svg`

Attach `out/anchor.png`.

```
Write a single self-contained SVG file that redraws the attached app icon as clean vector
shapes. Requirements:
- viewBox="0 0 512 512", no width or height attributes.
- Regular hexagons with exact geometry (pointy-top, all the same size, laid out on a true
  hexagonal grid computed from one radius value), clipped to the region's outline.
- Only these colours, exactly: #F6F3EC, #1B2430, #C8862A, #2F6F73, #C9D3D1.
- One hexagon filled #C8862A; the same one as in the attached image.
- Outlines as strokes of one constant width, with stroke-linejoin="round".
- No text, no gradients, no filters, no scripts, no external references, no embedded images.
- Group the hexagons in one <g>, the region outline in another, each with an id.
Give me only the SVG code.
```

Then, for the smallest sizes:

```
Now write a second SVG, viewBox="0 0 32 32", that keeps the same idea but simplified so that it
is clear at 16 pixels: at most seven hexagons, thicker strokes, the same five colours, one
hexagon in #C8862A. Give me only the SVG code.
```

Save as `out/mark_small.svg`.

## A monochrome mark — `out/mark_mono.svg`

```
Write a third version of the first SVG using a single colour, currentColor, for every stroke and
fill, with the accent hexagon shown as a solid fill and the others as outlines only. Same
viewBox. Give me only the SVG code.
```

## Documentation diagrams

One prompt per diagram; the facts in each come from `docs/SPEC_PHASE_0_1.md` and must not be
changed by the model. Example, the frame:

```
Write a single self-contained SVG diagram, viewBox="0 0 960 420", explaining how a research
mapping tool organises a country. Three columns, left to right, joined by arrows:
1. "Boundaries": an irregular region divided into four districts.
2. "Hexagon grid": the same region covered by a regular grid of hexagons.
3. "Crosswalk": a small table of three rows and three columns with the headers "cell",
   "district", "province".
Under each column, its label in a sans-serif system font, 16 px, colour #1B2430.
Colours: background #F6F3EC, lines #1B2430, fills #C9D3D1 and #2F6F73, one hexagon #C8862A.
Constant stroke width. No gradients, filters, scripts, external references or embedded images.
Give me only the SVG code.
```

Read every label in the result. A diagram is the one place text is generated, and it must say
what the specification says.
