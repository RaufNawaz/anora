# Artwork behind the social (link preview) image

The link preview is 1200 × 630 pixels. **The name and tagline are not generated**: they are set
in real type over this artwork from an HTML template, so they are sharp and correct. Gemini
makes only the background. Attach `out/anchor.png`.

```
[PASTE THE STYLE BLOCK FROM 00_style_block.md HERE]

Match the visual style of the attached image exactly. Create a wide landscape image, close to
1.9 to 1 in proportion, to be used as the background of a link preview card. A title will be
placed over the left half afterwards, so the left half must be nearly empty: only the flat paper
background with, at most, a few very faint hexagon outlines.

The subject, in the right half: a large field of hexagon cells forming the edge of a region and
running off the right side of the image. The cells are shaded in four steps from the mist colour
to the teal colour, in a pattern that looks like real variation across a map, with larger areas
of similar shade and gradual change between them. Exactly one cell is in the accent colour.
```

Save as `out/social_background.png`. Crop to 1200 × 630 afterwards; the model's proportions are
approximate.
