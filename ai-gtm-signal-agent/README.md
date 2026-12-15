# AI GTM Signal Agent v1
Built for Abdul Raza. Reads public RSS and Atom sources, dedupes against a CSV ledger, scores every signal with an explainable rubric, writes a one page morning brief. Nothing posts itself. Nothing messages anyone. Abdul approves every move.

## Run it
python3 signal_agent.py
That fetches the feeds in sources.json, appends new signals to signal-ledger.csv and writes morning-brief.md.

Offline test with the sample feed:
python3 signal_agent.py --sample sample-feed.xml --ledger /tmp/test-ledger.csv --brief /tmp/test-brief.md

## Scoring
Relevance 40, money signal 30, timing 20, actionable 10. Under 50 is skipped, 50 to 74 goes in the brief, 75 and up leads it. Every score shows its four numbers. v1 scoring is deterministic keyword scoring so it runs with no API key. The LLM version of the same rubric is in scoring_prompt.md, ready for n8n with Claude or Grok.

## Sources
sources.json starts with two verified HubSpot blog feeds. Add a source only after opening its feed and seeing clean XML. Clay, GoHighLevel and n8n changelogs go in once their feed URLs are verified the same way. No LinkedIn scraping, ever.
Rule for keeping a source: it has to produce a signal Abdul acted on in its first two weeks, or it comes out.

## Failure rule
Every source failure is named in the brief. No silent empty briefs. Systems that do not break quietly.

## Ledger
signal-ledger.csv is the audit trail. Never delete a row. Skipped is a status. The outcome column is the demo, what actually happened after Abdul acted.

## Status
v1 core built and tested offline on the sample feed, including dedupe on a second run. Live feed run, 30 signal tuning set and the two minute demo are next. No users or results claimed.
