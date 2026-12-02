# Login Background Slideshow Design

## Intent

Use the existing login slide images as a full-page background slideshow so the dark empty area around the login card has the same visual treatment as the image panel.

## Goals and constraints

- Rotate through the existing login images every 4 seconds and loop continuously.
- Keep a dark overlay so the login form remains legible.
- Keep the slideshow limited to login mode and respect reduced-motion preferences.
- Keep the current image panel and its controls; reuse the already-loaded images rather than adding another asset list.

## Approaches

- Reuse the login gallery and mirror its active image onto a fixed, darkened page background (chosen: uses the existing image loading and fallback behavior).
- Add a second independent background gallery (rejected: duplicates loading, fallback, and timer logic).

## Implementation calls

Update the existing carousel interval from 3 to 4 seconds. Add a page-level background layer driven by the active gallery image, with a dark overlay and reduced-motion-safe transitions. Ensure the layer is hidden outside login mode and does not intercept input.
