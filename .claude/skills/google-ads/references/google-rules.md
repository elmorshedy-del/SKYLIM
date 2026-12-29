# Google's rules we rely on

Read on December 28 and 29, 2026. `H/` is support.google.com/google-ads/answer/, `E/` support.google.com/google-ads/editor/answer/,
`P/` support.google.com/adspolicy/answer/.

| Rule | Page |
|---|---|
| **Text limits:** 3 to 15 headlines of 30 characters, 2 to 4 descriptions of 90, two paths of 15; at most 3 such ads switched on in an ad group. Link text 25 and its lines 35; callouts 25 | H/7684791, H/2375416, H/6079510 |
| **Money:** up to 2x the daily budget on one day, 30.4x in a month | H/1704443 |
| **Total budget:** 3 to 90 days, never charged above it; new campaigns only, its kind can't be changed later. Editor can't create one for Search yet | H/10486938, H/15137812 |
| **Bidding:** setting clicks by hand still exists for Search; "enhanced" CPC ended in March 2025 | H/2464960 |
| **AI Max** is on by default in new Search campaigns, with text customization and Final URL expansion. With the last one on, pinned text is not respected | H/15909989 |
| **Blocked words** cover misspellings and capitals, not plurals, synonyms or other close variants: add those | H/2453972 |
| **Google adds its own** links, short points, pictures and call button to ads, from the website, unless account-level automated assets are turned off | H/7175034 |
| **Editor file:** English headers, one item a row, a blank cell changes nothing, dates YYYY-MM-DD, no start date in the past; a campaign without a location shows everywhere | E/57747, E/33114 |
| **Ad text:** no phone number, no odd capitals, spacing, symbols or repetition | P/6021546 |
| **Car names** may be used to describe the car we drive; a limit comes only if the owner of the mark complains. Keep enough headlines without it | P/6118 |
| **Identity check:** a deadline by email; name and country become public; ads can be paused if it's missed | P/9703665 |
| **Uploading bookings** by click ID from a file is called legacy and still works. Wait 4 to 6 hours after creating the goal; allow 1 to 2 days to show | H/7014069 |
| **New-customer credit:** terms vary; it can take about 5 weeks to arrive | H/6388096, H/2393021 |
| **Call-only ads** can't be made since February 2026 | trade press |

Tested by others, not stated by Google (an import into Editor 2.14.2, November 2026): the columns `AI Max`, `Text customization`
and `Final URL expansion` take `Disabled`; `EU political ads` takes `Doesn't have EU political ads`, and Editor won't post
without it. **Not documented:** the file's value for "people in, or regularly in" a place. That is why LAUNCH.md sets it by hand.
