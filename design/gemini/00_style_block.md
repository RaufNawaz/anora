# The style block

**Proposed, not approved.** Paste the block below, unchanged, at the top of every image prompt.
After step 1 (`01_directions.md`), rewrite it to the chosen direction and do not touch it again
without re-making the anchor image.

The direction proposed here is "survey sheet": Anora as a printed research map, calm and exact,
closer to an atlas plate than to a tech product. The reasoning: the tool is for academic
researchers, its results carry caveats and are never worded as causes, and the picture of it
should look careful, not excited.

```
VISUAL STYLE (apply to everything below):
A flat, printed-atlas illustration style. Shapes are simple and geometric with clean, even edges,
drawn as solid flat areas of colour with a thin dark outline of constant weight. No gradients, no
glow, no 3D rendering, no photographic texture, no drop shadows. The only texture allowed is a
faint paper grain.
Palette, using only these colours:
  paper   #F6F3EC  (background)
  ink     #1B2430  (outlines and the darkest shapes)
  ochre   #C8862A  (the single accent; used sparingly, on one thing per image)
  teal    #2F6F73  (secondary areas)
  mist    #C9D3D1  (quiet areas and distant shapes)
Motifs: hexagon cells in a regular grid, administrative boundary lines, contour-like curves.
Mood: calm, exact, scholarly. Generous empty space. The image contains no words, letters,
numbers or labels of any kind.
```

## The palette, for the interface

These five are the brand colours. They are **not** the colours used to show data on a map: those
come from tested data colour schemes and are chosen separately.

| Name | Hex | Role |
|---|---|---|
| paper | `#F6F3EC` | light background |
| ink | `#1B2430` | text and outlines; the dark theme's background |
| ochre | `#C8862A` | the one accent |
| teal | `#2F6F73` | secondary |
| mist | `#C9D3D1` | borders, quiet fills |

Not yet checked: contrast ratios of these pairs against WCAG AA, in either theme. That check is
part of building the interface, before the palette is treated as settled.
