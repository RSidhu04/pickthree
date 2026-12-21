# Ship and submit

Delete this file before submitting, or keep it as your own checklist.

## Deploy (about 30–45 minutes)

1. **Create the repo.** On GitHub, create a new public repo named `pickthree`. Then run:
   `git init && git add . && git commit -m "PickThree: Track 1" && git branch -M main && git remote add origin <url> && git push -u origin main`
   Check the Actions tab: the tests workflow should go green.
2. **Create the database.** At neon.tech, create a free project and copy the connection string (it starts with `postgresql://`).
3. **Deploy the app.** At render.com, choose New → Blueprint and pick the repo. When asked for `DATABASE_URL`, paste the Neon string. Leave `ANTHROPIC_API_KEY` empty unless you want AI summaries.
4. **Check it's live.** When the deploy finishes, open `<your-url>/api/health`. It must say `"database": "postgresql"`.
5. **Prove persistence.** Add a listing to the shortlist, then use Manual Deploy → Deploy latest commit on Render. Refresh: the shortlist should still be there.
6. **Check your phone.** Open the URL on your phone and tap through: a listing, the shortlist, Assumptions.
7. **Record what happened.** Write anything that broke, and how you fixed it, into "What broke" in the decision log.

## Video (3–5 minutes, on the live URL)

1. **About 30 seconds:** Maya, 40 listings, 10 minutes, and why flip and rental need different math.
2. **About 90 seconds:** the core flow. Point out the top 3, open #1, read the verdict and checks, scroll the worksheet, add it to the shortlist with a note, switch to Rent, open Shortlist.
3. **About 45 seconds:** open P029. It ranks well, but the app flags 4 beds in 872 sq ft and an ARV far above the Houston median. Then turn on the stress test. Use this to explain why the ranking explains itself and why bad data is flagged, not hidden.
4. **About 30 seconds:** one thing you cut (per-listing ARV overrides) and why.
5. **About 30 seconds:** one place the AI was wrong and how it was caught. Use a real example from your AI log.
6. **About 20 seconds:** what you'd build next.

## Submission checklist

- [ ] Name, email, resume or LinkedIn (send an accurate one)
- [ ] Track 1: Investor Marketplace
- [ ] Live URL (no login needed)
- [ ] Repo URL
- [ ] Video URL (unlisted YouTube or Loom)
- [ ] AI history: share link or transcript file
- [ ] `docs/AI_LOG.md` and `docs/DECISION_LOG.md` finished, with no **[You]** or TODO left
- [ ] README: Live URL and Video lines filled in
- [ ] Start time: Dec 21, 2026, ___:___ CT (when the build began in the AI chat). End time: ___. Hours actually worked: ___
