#!/usr/bin/env python3
"""AI GTM Signal Agent v1. Stdlib only.
Fetches RSS/Atom sources, dedupes against a CSV ledger, scores each signal
with an explainable rubric, writes a morning brief. Nothing posts or messages.
Scoring here is deterministic keyword scoring so v1 runs with no API key.
The LLM scoring prompt in scoring_prompt.md replaces it in n8n/Claude later.
"""
import argparse, csv, hashlib, json, re, sys
import urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(__file__).parent
FIELDS = ["signal_id","date_found","source_name","source_url","headline","what_happened",
"score_relevance","score_money","score_timing","score_actionable","score_total",
"why_it_matters","suggested_move","status","outcome","notes"]

RELEVANCE = ["revops","gtm","crm","agency","agencies","outbound","clay","hubspot",
"gohighlevel","highlevel","n8n","automation","ai agent","salesforce","pipeline",
"lead generation","retention","onboarding","workflow"]
MONEY = ["hiring","hire","job","funding","raised","series a","series b","growth",
"revenue","clients","expansion","launch","pricing","acquisition","partner"]
ACTION = ["hiring","launch","release","update","partner","webinar","event","report","guide"]

def clean(t): return re.sub(r"\s+"," ", re.sub(r"<[^>]+>"," ", t or "")).strip()
def slug(t): return re.sub(r"[^a-z0-9]+","-", t.lower()).strip("-")[:48] or "signal"

def parse_date(s):
    if not s: return None
    try: return parsedate_to_datetime(s)
    except Exception: pass
    try: return datetime.fromisoformat(s.replace("Z","+00:00"))
    except Exception: return None

def parse_feed(xml_bytes, source_name):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter():
        if it.tag.rsplit("}",1)[-1] not in ("item","entry"): continue
        d = {}
        for ch in it:
            tag = ch.tag.rsplit("}",1)[-1]
            if tag == "link" and ch.get("href"): d["link"] = ch.get("href")
            elif tag in ("title","link","description","summary","pubDate","published","updated"):
                d.setdefault(tag, clean(ch.text))
        if d.get("title") and d.get("link"):
            items.append({"source_name":source_name,"source_url":d["link"],
              "headline":d["title"],"what_happened":(d.get("description") or d.get("summary") or "")[:400],
              "published":parse_date(d.get("pubDate") or d.get("published") or d.get("updated"))})
    return items

def hits(text, words): return sum(1 for w in words if w in text)

def score(sig, now):
    text = (sig["headline"]+" "+sig["what_happened"]).lower()
    rel = min(40, hits(text, RELEVANCE)*7)
    money = min(30, hits(text, MONEY)*8)
    pub = sig.get("published")
    if pub:
        age_h = max(0,(now-pub.astimezone(timezone.utc)).total_seconds()/3600)
        timing = 20 if age_h<=24 else 16 if age_h<=72 else 11 if age_h<=168 else 5 if age_h<=720 else 2
    else:
        timing = 8
    act = min(10, hits(text, ACTION)*3 + (4 if rel>=21 else 0))
    return rel, money, timing, act

def move(sig, total):
    if total < 50: return "none"
    t = (sig["headline"]+" "+sig["what_happened"]).lower()
    if "hiring" in t or "job" in t: return "Check who is hiring and what gap the role reveals. Comment or DM angle only after engaging first."
    if any(w in t for w in ("launch","release","update")): return "Test the update in a sandbox build, then post what actually changed for agency RevOps."
    return "Write one plain post or comment tying this to a real agency RevOps failure mode."

def load_ledger(path):
    if not path.exists(): return [], set()
    with path.open(newline="",encoding="utf-8") as f: rows=list(csv.DictReader(f))
    return rows, {r["source_url"] for r in rows if r.get("source_url")}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=str(HERE/"sources.json"))
    ap.add_argument("--ledger", default=str(HERE/"signal-ledger.csv"))
    ap.add_argument("--brief", default=str(HERE/"morning-brief.md"))
    ap.add_argument("--days", type=int, default=14, help="only signals published within this many days")
    ap.add_argument("--sample", help="local RSS/Atom file to run offline instead of fetching")
    args = ap.parse_args()
    now = datetime.now(timezone.utc)
    sources = json.loads(Path(args.sources).read_text())
    ledger_path = Path(args.ledger); rows, seen = load_ledger(ledger_path)
    signals, failures = [], []
    if args.sample:
        signals = parse_feed(Path(args.sample).read_bytes(), "Sample feed")
    else:
        for s in sources:
            try:
                req = urllib.request.Request(s["url"], headers={"User-Agent":"AI-GTM-Signal-Agent/1.0"})
                with urllib.request.urlopen(req, timeout=20) as r: data = r.read()
                got = parse_feed(data, s["name"])
                if not got: failures.append(f"{s['name']}: feed opened but no items parsed")
                signals += got
            except Exception as e:
                failures.append(f"{s['name']}: {type(e).__name__} {e}")
    # Recency gate: feeds backfill months of old items. A morning brief is
    # about what changed, so old signals never enter the ledger.
    from datetime import timedelta
    cutoff = now - timedelta(days=args.days)
    signals = [s for s in signals if not s.get("published") or s["published"].astimezone(timezone.utc) >= cutoff]
    new_rows = []
    for sig in signals:
        if sig["source_url"] in seen: continue
        seen.add(sig["source_url"])
        rel, money, timing, act = score(sig, now); total = rel+money+timing+act
        row = {k:"" for k in FIELDS}
        row.update({"signal_id":now.strftime("%Y%m%d")+"-"+slug(sig["headline"]),
          "date_found":now.date().isoformat(),"source_name":sig["source_name"],
          "source_url":sig["source_url"],"headline":sig["headline"],
          "what_happened":sig["what_happened"],"score_relevance":rel,"score_money":money,
          "score_timing":timing,"score_actionable":act,"score_total":total,
          "why_it_matters":"","suggested_move":move(sig,total),
          "status":"new" if total>=50 else "skipped","outcome":"","notes":""})
        new_rows.append(row)
    rows += new_rows
    with ledger_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    passed = sorted([r for r in new_rows if int(r["score_total"])>=50],
                    key=lambda r:-int(r["score_total"]))[:10]
    lines = [f"# Morning brief, {now.date().isoformat()}","",
      f"New signals checked: {len(new_rows)}. Passed 50: {len(passed)}.",""]
    if failures:
        lines += ["Source failures, named not hidden:"]+[f"- {x}" for x in failures]+[""]
    if not passed: lines.append("Nothing passed the bar today. That is a valid brief.")
    for r in passed:
        lines += [f"## {r['score_total']}/100. {r['headline']}",
          f"Source: {r['source_name']}. {r['source_url']}",
          f"Scores: relevance {r['score_relevance']}/40, money {r['score_money']}/30, timing {r['score_timing']}/20, actionable {r['score_actionable']}/10",
          f"What happened: {r['what_happened'] or 'See source.'}",
          f"Your move: {r['suggested_move']}",""]
    Path(args.brief).write_text("\n".join(lines),encoding="utf-8")
    print(f"checked={len(new_rows)} passed={len(passed)} failures={len(failures)} brief={args.brief}")
    return 0

if __name__ == "__main__": sys.exit(main())
