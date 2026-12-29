// The mark (decision 12, docs/VISION_1_0.md Move 8): a hexagon divided as H3 divides a cell, one centre and six
// around (aperture 7, so rotated 19.1 degrees), ink outlines, the centre the ochre seal: the grid the frame is built
// on. Drawn as code, so there is no image file and no image licence; app.css colours it from the theme (.mark-cell,
// .mark-seal). At 16 px and under the inner lines drop and it is a hexagon with an ochre centre, as index.html's favicon.
import { useId } from "react";

const OUTER = "M88.11 72.00 L50.00 94.00 L11.89 72.00 L11.89 28.00 L50.00 6.00 L88.11 28.00Z";
const CENTRE = "M60.89 62.57 L44.56 65.71 L33.67 53.14 L39.11 37.43 L55.44 34.29 L66.33 46.86Z";
const AROUND = [
  "M88.11 72.00 L71.77 75.14 L60.89 62.57 L66.33 46.86 L82.66 43.71 L93.55 56.29Z",
  "M66.33 90.86 L50.00 94.00 L39.11 81.43 L44.56 65.71 L60.89 62.57 L71.77 75.14Z",
  "M39.11 81.43 L22.78 84.57 L11.89 72.00 L17.34 56.29 L33.67 53.14 L44.56 65.71Z",
  "M33.67 53.14 L17.34 56.29 L6.45 43.71 L11.89 28.00 L28.23 24.86 L39.11 37.43Z",
  "M55.44 34.29 L39.11 37.43 L28.23 24.86 L33.67 9.14 L50.00 6.00 L60.89 18.57Z",
  "M82.66 43.71 L66.33 46.86 L55.44 34.29 L60.89 18.57 L77.22 15.43 L88.11 28.00Z",
];

/** The seven-cell mark, `size` px square; decorative (the study's title or the wordmark beside it names the page). */
export function Mark({ size = 24 }: { size?: number }) {
  const clip = `mark-${useId().replace(/[^\w-]/g, "")}`;
  return (
    <svg className="mark" width={size} height={size} viewBox="0 0 100 100" aria-hidden="true" focusable="false">
      <defs><clipPath id={clip}><path d={OUTER} /></clipPath></defs>
      <path className="mark-seal" d={CENTRE} />
      {size > 16 && (
        <g className="mark-cell" clipPath={`url(#${clip})`} strokeWidth={75 / size}>
          {[...AROUND, CENTRE].map((d) => <path key={d} d={d} />)}
        </g>
      )}
      <path className="mark-cell" d={OUTER} strokeWidth={(size > 16 ? 120 : 160) / size} />
    </svg>
  );
}
