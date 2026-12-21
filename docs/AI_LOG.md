# AI Log

> Draft. The factual parts below describe what the AI did during the build. Every section marked **[You]** has to be written by you, about what you actually did. Don't submit it with those sections empty or invented, because reviewers will compare this log with your exported history and your video.

## Tools I used

- **Claude (claude.ai, Claude Opus 5.5):** read the challenge repo and track briefs, recommended Track 1, then wrote the backend, frontend, tests, deploy config and first drafts of these docs. It also ran the tests, ran the app against a local Postgres 16, and clicked through it in a headless browser at desktop and phone sizes.
- **[You]** Any other tools you used, for example to check the formulas, review the code, or deploy.

## Three prompts that mattered

1. **"https://github.com/manpow/intern-build-challenge"** (with a screenshot of the challenge email). The AI summarised the rules and scoring, compared the three tracks, and recommended Track 1. **[You]** Say why you agreed.
2. **"now do the github thing"**. The AI built the Track 1 app: deal math, explainable ranking, data checks, shortlist, assumptions, stress test, an optional AI summary with a number checker, and 50 tests.
3. **[You]** Your most important follow-up prompt, for example asking it to explain a formula, challenging an assumption, or fixing something you found. Say what you did with the answer.

## Where the AI was wrong

Caught by the AI during its own checks (state this honestly, as the AI's catches, not yours):

- It wrote a ranking test claiming listing B had the higher return. Working the numbers by hand showed B's return was actually lower, so the test proved nothing. The fixture was rebuilt with hand-checked numbers.
- Its first compare-table layout pushed the second property off-screen. This was caught from a screenshot, not from the tests.

Things the AI stated that you should verify rather than trust:

- The per-state property-tax rates (TX 1.6%, GA 0.9%, TN 0.6%, IN 0.8%, MO 1.0%) came from the model's general knowledge, not a cited source.
- The default model name for AI summaries (`claude-haiku-5-5`) and Render's free-tier terms.

**[You]** At least one thing *you* caught: a formula you disagreed with, a bug you found while testing the live site, or an assumption you changed. Say what it produced, how you noticed, and what you changed.

## How I verified the work

- **Hand-worked tests:** the math tests compare each result with arithmetic written out by hand, not with the function's own output. For example, listing P004: NOI $19,860, cap rate 11.8%, mortgage $733.50/mo, cash-on-cash 17.8%. The mortgage formula is also checked against the textbook value ($100k at 6% over 30 years is $599.55/mo).
- **Edge cases covered:** the 70% rule boundary, zero interest rate, all-cash purchase, unknown state, missing data that blocks one strategy but not the other, and pending listings.
- **Persistence:** the shortlist and assumptions survive a fresh app instance on the same database. This was tested on SQLite and on Postgres 16.
- **[You]** What you checked yourself, for example re-deriving one flip and one rental by hand or on a calculator, reading `finance.py` line by line, and testing the deployed site on your phone.

## What I did without AI

**[You]** Which decisions were yours: picking the track, changing a default, choosing the host, deploying and fixing what broke. Also say what you wouldn't trust AI to do unsupervised on a team, based on this experience.

## Full history

- Claude conversation: **[You]** Add a share link, or a transcript file of the build portion saved in this repo, for example `docs/ai-history/claude-build.md`.
- Any other tools: **[You]**
