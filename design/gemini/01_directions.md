# Step 1 — three directions for the same icon

Purpose: choose Anora's visual direction by looking. Each prompt draws the same idea (a hexagon
grid laid over a region's outline, with one cell picked out) in a different style. Run each in a
new chat. Save what you get as `out/direction_a.png`, `_b.png`, `_c.png`.

## A — survey sheet (the direction proposed in `00_style_block.md`)

```
Create a square 1:1 app icon for a research mapping tool used by academics. It will be seen
small, on a desktop dock and a browser tab, so it must read clearly as a simple shape.

The subject: a single irregular region, like the outline of a province, filled with a regular
grid of hexagon cells. One hexagon near the centre is picked out in a warm accent colour. The
region sits centred with generous margin on all sides.

Style: a flat, printed-atlas illustration. Solid flat areas of colour with a thin dark outline of
constant weight. A faint paper grain. Use only these colours: background #F6F3EC, outlines
#1B2430, the one accent hexagon #C8862A, the other hexagons #2F6F73 and #C9D3D1.
The image contains no words, letters or numbers.
```

## B — instrument

```
Create a square 1:1 app icon for a research mapping tool used by academics. It will be seen
small, on a desktop dock and a browser tab, so it must read clearly as a simple shape.

The subject: a single irregular region, like the outline of a province, filled with a regular
grid of hexagon cells. One hexagon near the centre is picked out in a bright accent colour. The
region sits centred with generous margin on all sides.

Style: precise and technical, like the face of a measuring instrument. Thin, even, light lines
on a very dark background; the hexagon grid drawn as fine linework, not filled areas; only the
one accent hexagon is a solid fill. Use only these colours: background #0F1720, lines #9FB3C8,
the accent hexagon #E0A63A.
The image contains no words, letters or numbers.
```

## C — cut paper

```
Create a square 1:1 app icon for a research mapping tool used by academics. It will be seen
small, on a desktop dock and a browser tab, so it must read clearly as a simple shape.

The subject: a single irregular region, like the outline of a province, filled with a regular
grid of hexagon cells. One hexagon near the centre is picked out in a warm accent colour. The
region sits centred with generous margin on all sides.

Style: layered cut paper. Each hexagon is a separate flat paper piece with a very soft, short
shadow beneath it, as if lifted a millimetre off the sheet. Matte paper, no gloss. Use only these
colours: background #EFEAE0, paper pieces #2F6F73, #6FA3A0 and #D9D2C3, the accent hexagon
#C8862A.
The image contains no words, letters or numbers.
```

## Then

Tell Claude which one you chose and what you would change. `00_style_block.md` is rewritten to
match, and every later prompt inherits it.
