# AI GTM Signal Agent v2
Built for Abdul Raza. Reads public RSS and Atom sources, dedupes against a CSV ledger, scores every signal with an explainable rubric, writes a one page morning brief. Nothing posts itself. Nothing messages anyone. Abdul approves every move.

## Run it
python3 signal_agent.py
That fetches the feeds in sources.json, appends new signals to signal-ledger.csv and writes morning-brief.md. A second run the same day checks 0 new signals (dedupe) and the brief still shows everything that passed today.

Offline test with the sample feed:
python3 signal_agent.py --sample sample-feed.xml --ledger /tmp/test-ledger.csv --brief /tmp/test-brief.md

## Scoring
Relevance 40, money signal 30, timing 20, actionable 10. Under 50 is skipped, 50 to 74 goes in the brief, 75 and up leads it. Every score shows its four numbers.

Two scorers, and the brief always labels which one ran:
- LLM scorer (v2): set ANTHROPIC_API_KEY or OPENAI_API_KEY in your environment. Optional ANTHROPIC_MODEL / OPENAI_MODEL override the defaults (claude-sonnet-4-5 / gpt-4o-mini). The model reads the source text, scores the same rubric, and returns why it matters plus one move. It is told to score only what the source says and never invent a company, number, date or person. To control cost, only the top 25 keyword candidates per run go to the LLM (--llm-limit to change); the rest keep keyword scores.
- Keyword scorer (fallback): deterministic, runs with no API key, so the agent never depends on a paid API to produce a brief.

Keys come from the environment only. No key is read from a file, stored, or written to the ledger or brief. Force a scorer with --scorer keyword or --scorer llm; if llm is forced with no key, the brief names that failure and keyword scores are used.

## Sources (11, verified clean XML on 20 Dec 2026)
HubSpot Marketing Blog, HubSpot Sales Blog, We Work Remotely Sales and Marketing Jobs, Digiday Agency News, Himalayas Remote Jobs, Clay Changelog, Clay Blog, n8n Blog, TechCrunch Startups and Funding, SaaStr, Zapier Blog.
Add a source only after opening its feed and seeing clean XML. GoHighLevel has no working public RSS feed at the URLs checked (404 on 20 Dec 2026), so it is not in v2. No LinkedIn scraping, ever.
Rule for keeping a source: it has to produce a signal Abdul acted on in its first two weeks, or it comes out.

## Failure rule
Every source failure is named in the brief. No silent empty briefs. Systems that do not break quietly.

## Ledger and outcome tracking
signal-ledger.csv is the audit trail. Never delete a row. Skipped is a status. Columns include status (new, approved, done, skipped) and outcome.
After acting on a signal, log what actually happened:
python3 signal_agent.py --log-outcome <signal_id> "commented, author replied"
That sets status to done (override with --set-status approved or skipped). The outcome column is the demo: what happened after Abdul acted, reply or no reply.

## Status
v2 built 20 Dec 2026: 11 verified sources (up from 4), LLM scoring path with keyword fallback, outcome logging, brief shows all of today's passed signals. Tested offline on the sample feed including dedupe, LLM request and response parsing tested with a mocked provider (no API key was available in the build environment, so no live LLM run yet). First v2 live run, keyword scorer: 225 new signals checked across the day, 2 passed 50, top score 52. Honest read: keyword scoring is still thin, the LLM scorer and two weeks of outcome logging are what make the brief useful. No users or results claimed.
