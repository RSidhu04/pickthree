# AI Log

## Tools I used

- **Claude (claude.ai chat, Claude Opus 5.5):** summarised the challenge and recommended Track 1; wrote the app, tests, CI and deploy config; walked me through running it locally, pushing to GitHub and deploying on Neon and Render, explaining each error from my screenshots; walked me through the rental math line by line. At the end, at my request, it wrote the `HEAD /` fix and drafted this log and the decision log's deployment notes from our conversation, including the answers I asked it to fill in about my own choices.
- **Claude Code:** I tried to use it for the final changes, but my Claude account is provided by my university and the organisation has Claude Code turned off.

## Three prompts that mattered

1. **The challenge repo link, with a screenshot of the email.** Claude summarised the rules and scoring, compared the three tracks and recommended Track 1. I took Claude's recommendation without comparing the three tracks in depth myself.
2. **"now do the github thing".** Claude built the app: deal math, explainable ranking, data checks, shortlist, assumptions, stress test and tests. I ran it locally (all tests passed), clicked through it, then deployed it.
3. **"do this, I will do the video".** I asked Claude to make the remaining code change and fill in these logs while I recorded the video. It wrote the `HEAD /` fix with a test and drafted this log and the decision log's deployment notes. I applied the changes, ran the tests (51 passed) and pushed. I didn't change the wording.

## Where the AI was wrong

- **A bug in the code it wrote.** The home route only accepted GET. Render's deploy logs showed its startup probe getting `HEAD / → 405 Method Not Allowed`. Claude pointed it out from my screenshot of the logs. The fix lets the route accept GET and HEAD; the new test fails on the old code (405) and passes on the new.
- **An instruction that didn't work.** Its command for saving my GitHub token read the token from my clipboard, but my clipboard still held the command I had just copied, so Git got the command text as the password. The fix was a version that waits for me to copy the token before reading the clipboard.
- **Mistakes it caught in its own work during the build:** a ranking test whose numbers didn't test what it claimed, and a compare-table layout that pushed a column off-screen.
- **Not verified:** the per-state property-tax rates (TX 1.6%, GA 0.9%, TN 0.6%, IN 0.8%, MO 1.0%) come from the model's general knowledge, not a cited source.

## How I verified the work

- I ran the app's own rental math for listing P004 in Terminal and compared every line with hand-worked values: all-in $168,000, collected rent $29,035.20, NOI $19,860.38, mortgage $733.50/mo, cash flow $921.54/mo, cash-on-cash 17.8%. The hand-worked values came from Claude's walkthrough; I didn't recompute them myself.
- 51 tests pass locally and in GitHub Actions. The math tests compare results with arithmetic written out by hand, not with the function's own output.
- After deploying, `/api/health` reported `postgresql`, and a shortlisted listing with its note survived a manual redeploy.

## What I did without AI

Choosing the track and doing the deployment were mine, with Claude giving step-by-step instructions: I created the GitHub repo and an access token, granted Render access to the repo, set up the Neon database and chose its direct connection, deployed, and ran the redeploy test. When something failed, I sent screenshots and fixed it.

I wouldn't let AI act unsupervised on anything it can't see or check itself. Its token instruction failed because it couldn't see my clipboard, and it drafted parts of this log about my own work. I'd use it to write and explain code, but I'd check deployments, credentials and any claim about what I did.

## Full history

- Claude conversation: [You: share link, or a transcript file saved in this repo such as `docs/ai-history/claude.md`.]
- Claude Code: no history, because my organisation blocks it.
