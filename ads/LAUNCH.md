# Putting test 1 in Google

About an hour, once. Only you can do it: it is your account and your card. No ad can run, or cost anything, until step 7.
Google moves its menus around: if a name here isn't there, ask the agent.

1. **Open the account** at [ads.google.com](https://ads.google.com). If Google walks you through a first campaign, choose
   *Create an account without a campaign* (or *Switch to Expert Mode*). Country United States, time zone New York, US
   dollars: choose with care, they stay. Look for a new-customer credit: usually "spend $500, get $500", and it must be
   accepted before you spend. Add your card, and start the identity check if Google asks.
2. **Turn on auto-tagging:** *Admin > Account settings > Auto-tagging*. Without it no booking can be matched to a click.
3. **Turn off automatic changes:** *Recommendations > Auto-apply*, everything off. Then *Assets*, the three dots, *Account-level
   automated assets*, and turn off all but the business name and logo. Otherwise Google adds a call button and lines it copies
   from the website, which nobody has checked.
4. **Import the ads.** Install [Google Ads Editor](https://ads.google.com/home/tools/ads-editor/) (free), sign in, download the
   account. *Account > Import > From file*, choose `ads/out/test1-google-ads-editor.csv`. If the prices or dates changed since
   it was made, run `python3 tools/google_ads.py build` first. Keep the changes, press *Check locations*, then *Check changes*.
   A warning that partner sites are off is expected. An error is not: stop and ask the agent.
5. **Post it**, then look at both campaigns on ads.google.com and compare:
   - status **Paused**; end date January 31, 2027
   - networks: Google Search only, no Search partners, no Display Network
   - bidding: Manual CPC; daily budget $18 and $12
   - AI Max: off
   - locations: the eight New Jersey counties, and the United States for the other
   - *Location options*: choose **Presence: people in or regularly in** for both. The file can't set this one, and without it
     Google also shows the New Jersey ads to people elsewhere who are only interested in New Jersey
6. **Count paid bookings:** *Goals > Conversions > New conversion action*, import, from clicks, by file. Name it exactly
   **Paid reservation**, with a different value for each, counting every one. Make it the only primary goal, and leave
   "enhanced conversions for leads" off: it wants another kind of file. Google needs 4 to 6 hours before the first upload.
7. **Start:** switch both campaigns to Enabled on Monday, January 4. Starting later is fine, but they still end on January 31.
   Never let them run past it: the prices in them would be wrong.
8. **Every Monday:** open `/admin/exports/google-ads-conversions.csv` on the website, save it, and upload it under *Goals >
   Conversions > Uploads*. Bookings show in Google a day or two later; sending the same one twice does no harm. Google calls this
   way "legacy" but still takes it, and the website's own count stays the one we trust. In Google Ads download *Insights and reports > Search terms*. Give the agent that file and each
   campaign's spend, clicks and bookings.

**To stop everything at once:** Google Ads, *Campaigns*, tick both, *Pause*.

If you prefer a fixed total Google can never pass, make the two campaigns by hand with a *campaign total budget* of $504 and
$336: the file can't create those yet, and the kind of budget can't be changed afterwards.
