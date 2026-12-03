# Celeste Christmas homepage draft

This is the standalone design snapshot, not an integration into SKYLIM. Its HTML, CSS, JavaScript, images, logo, and fonts are unchanged from the private preview delivered on December 3, 2026 UTC (source snapshot `69ff977287c50b2d8226467a6e5608b9370063f1`). The hero depicts a chauffeur opening the Escalade's rear door for a passenger, with Rockefeller Center in the background. It uses an AI-generated still with subtle CSS motion, not live footage.

## Preview locally

From the repository root:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs/design-drafts/celeste-christmas
```

Open `http://127.0.0.1:8000/`. The draft is self-contained; no build step, backend, or keys are needed. Its reservation fields and buttons are a local demo and do not make bookings or send data.

## Handoff for later integration

- Use `index.html`, `full.css`, `editorial.css`, and `place.css` as the design reference. The active hero asset is `rockefeller-chauffeur-closeup.webp`. Keep the white palette, existing wordmark, typography, subtle frost and responsive layout.
- Preserve SKYLIM's existing routing, booking and payment flows, tracking, metadata, and analytics. Connect real reservation controls to the existing app rather than copying the demo handlers in `full.js`.
- Keep relative asset paths working. Retain the font licenses and the existing reduced-motion behavior. The reference photographs are linked in the draft for context, not bundled as hero assets.
- This branch only stores the draft under documentation. Integration, production build changes, merging, and deployment are separate work.
