# Celeste brand: logo, type and photographs

## The logo

The Rising Star: a midnight disc, a horizon, a star rising over it with its reflection on the water, the name
*Celeste* in script and LUXURY LIMOUSINE in spaced capitals beneath.

- **Source.** The logo was supplied as a short film, kept here as `rising-star.mp4`. There is no other master
  file. Its geometry and choreography were measured from the film frame by frame and live as named constants
  in `marketing/brand.py`, which draws the logo as SVG. It stays sharp at any size and needs no image or font
  request.
- **Colour.** Navy `#0A0E1C` for the disc and lettering, on white. The star, horizon and light take the white
  of the page.
- **Lettering.** Pinyon Script for the name. Bodoni Moda capitals, tracked 0.30 em, for the tagline.
  `tools/make_brand.py` outlines both into SVG paths in `static/brand/` (`wordmark.svg`, `tagline.svg`).

| Form | Used in | Proportions |
|---|---|---|
| `lockup("primary")` | footer (190 px wide, 160 on phones), share image | emblem over name over tagline. The name is 1.28 times the disc's width; the tagline is exactly as wide as the disc |
| `lockup("compact")` | site header (62 px tall, 52 on phones), app pages (48 px) | emblem beside the name, the tagline beneath it. The tagline is exactly as wide as the name; the disc is 0.92 times the height of the two lines |
| `favicon_svg()` | browser tabs | the emblem alone |
| `tile_svg()` | home-screen icons | the emblem's night filling the square |

### Motion

The film's choreography is replayed in CSS, built from `brand.MOTION` by `motion_css()`. It lasts four seconds.

| Seconds | What happens |
|---|---|
| 0 – 0.5 | the disc appears |
| 0.25 – 0.95 | the horizon draws out from the centre |
| 0.34 – 1.54 | the star rises to the horizon |
| 0.6 – 1.1 | its reflection appears on the water |
| 1.26 – 2.57 | the flare: a bloom of light, two streaks, and the star pulses once |
| 1.6 – 2.4 | the name fades up |
| 1.9 – 2.6 | the tagline appears |
| 3.0 – 3.95 | a last twinkle |

The header logo plays as the page loads (`motion="intro"`). The footer logo plays once, when most of it has
scrolled into view (`motion="reveal"`, started by `static/site.js`). With reduced motion, or without CSS
animation, the finished logo shows at once.

The header logo is small (its disc 47 to 56 px across), where the film's light is too faint to notice. Its
flare is drawn brighter: the same shapes, sizes and timing as the film's, with the two streaks a pixel thick
(`brand.FLARE["small"]`). The footer and the share image keep the film's own light.

### Files made from the logo

| Files | Made by | Run it again when |
|---|---|---|
| `static/brand/wordmark.svg`, `tagline.svg` | `python3 tools/make_brand.py` | the name or tagline in `data.BRAND` changes |
| `static/favicon.svg` | `python3 build.py` | every build |
| `static/og.png`, `logo.png`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, `favicon.ico` | `python3 tools/make_images.py` | the logo's artwork changes |

`tests/test_brand.py` fails when any of these is out of date. The lettering records the text it spells, and
each raster image records the fingerprint of the artwork it was drawn from. The same tests hold the
proportions above, the order of the motion, and the finished logo shown under reduced motion.

## Type

- **Bodoni Moda** for display: headings and prices, with the italic for emphasis. It is set in its smaller
  optical sizes (18 for headlines, 12 for titles): the display cuts the browser would pick at heading sizes thin
  its hairlines to a fifth of a pixel (`static/site.css`, *hairlines*; `tests/test_brand.py` keeps every serif
  rule covered).
- **Manrope** for text, controls and small capitals.
- **Headlines are capitalised**: every heading and sub-heading, on the marketing pages and the app's, in headline
  style. Every word takes a capital except the short articles, conjunctions and prepositions inside it (*a, the,
  and, or, to, of, in, on, for, by, at…*): "A Private Lounge That Happens to Move." The first and last words, the
  first after a full stop or dash, and both halves of a hyphenated word always do ("All-Inclusive Pricing").
  Questions, buttons, links and body text stay in sentence case, and a capital follows every "&" wherever it
  appears ("Seating & Luggage"). `tests/test_seo.py` checks both.

Both are self-hosted Latin subsets in `static/fonts/`, under the SIL Open Font License (`OFL-*.txt`). Neither
has an arrow glyph, so arrows are drawn as icons (`marketing/icons.py`). Colours, spacing and type come from the
design tokens in `static/tokens.css`, taken from the Celeste Christmas design draft.

## Photographs

Each photograph has a named slot in `marketing/images.py`. Its file in `static/images/` is named after the slot,
and every `<img>` on the site carries `data-slot`. To find a photograph's file, inspect it on the page; to find
where a file is used, search for its slot.

| Slot | File | Where it appears |
|---|---|---|
| `hero.1` | `hero-1.webp` | home page hero, first slide |
| `hero.2` | `hero-2.webp` | home page hero, second slide |
| `services.airport` | `services-airport.webp` | home page, Services: *Airports & Private Aviation* |
| `services.hourly` | `services-hourly.jpg` | home page, Services: *By the Hour* |
| `services.transfer` | `services-transfer.webp` | home page, Services: *Across Town & Beyond* |
| `services.events` | `services-events.webp` | home page, Services: *Evenings & Occasions* |
| `standard` | `standard.jpg` | home page, *The Celeste Standard* |
| `cabin.1` | `cabin-1.webp` | *The Cadillac Escalade* carousel, first slide (*The Cabin*), on the home page and every landing page |
| `cabin.2` | `cabin-2.webp` | the same carousel's second slide (*Work*) |
| `cabin.3` | `cabin-3.webp` | the same carousel's third slide (*Unwind*) |
| `cabin.4` | `cabin-4.webp` | the same carousel's fourth slide (*Refresh*) |

The hero's slides take turns. Each shows for eight seconds, then the next fades in over it, and every slide moves
very slowly while it shows. The button in the hero's corner pauses both. Only the first slide's photograph is
fetched with the page; each of the others is fetched when its turn first comes. With reduced motion, or without
JavaScript, the first slide stays.

The Escalade's cabin photographs (the Cabin First design, `docs/design-drafts/celeste-cabin-first` on the
`design/celeste-christmas-draft` branch) show one at a time under the section's centred heading. The arrows, the
thumbnails, the left and right arrow keys while the carousel has focus, and a sideways swipe change the photograph.
Each slide has a label and a title (`label`, `caption`) and a small copy for its thumbnail, named after the slot
with `-thumb` (`cabin-1-thumb.webp`). Only the first photograph and the thumbnails are fetched with the section;
the others follow once the carousel is first touched, hovered or focused. They are AI-generated concept images,
and the caption says so.

- **To replace a photograph:** overwrite its file under the same name, or add one in another format and change
  `file`. Update its alt text and focal point (`focus`, the spot kept in view when a frame crops it). Then run
  `python3 build.py`. The width, height and cache-busting URL follow from the file.
  Use at least twice the size it is shown at: about 1800 px wide for the hero, 1300 px for the others.
- **To add a hero slide:** add `hero.3` (then `hero.4`, …) with its file, `hero-3.webp`. The slides show in
  number order. The first is what visitors see as the page opens, so keep the strongest photograph there.
- **To add a cabin slide:** add `cabin.5` with its file, `cabin-5.webp`, its thumbnail, `cabin-5-thumb.webp`
  (about 200 px wide), a label and a title.
- `tests/test_images.py` checks every slot: its file exists and is named after it, it has a description and a
  recorded source, and it appears where its section is. It also checks that no file goes unused.

The Services photographs of airports, journeys and evenings were supplied by the owner; the others are
AI-generated concept images from the Celeste Christmas design draft. Each slot's `source` records which.
