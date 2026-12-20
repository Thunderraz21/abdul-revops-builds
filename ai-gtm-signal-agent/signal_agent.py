#!/usr/bin/env python3
"""AI GTM Signal Agent v2. Stdlib only.
Fetches RSS/Atom sources, dedupes against a CSV ledger, scores each signal
with an explainable rubric, writes a morning brief. Nothing posts or messages.
LLM scoring runs when GEMINI_API_KEY, ANTHROPIC_API_KEY or OPENAI_API_KEY is set
in the environment (model overridable via GEMINI_MODEL / ANTHROPIC_MODEL / OPENAI_MODEL).
With no key it falls back to deterministic keyword scoring. The brief always
labels which scorer ran. No keys are read from files or stored anywhere.
"""
import argparse, csv, hashlib, json, os, re, sys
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


LLM_SYSTEM = """You score GTM signals for Abdul Raza. He helps US and UK agencies generate revenue by automating RevOps with AI: CRM, outbound, delivery, retention, reporting. Score only what the source text says. Never invent a company, number, date or person. Rubric: relevance 40 (agencies, RevOps, CRM, outbound, AI automation), money 30 (hiring, funding, growth, named pain someone pays to fix), timing 20 (fresh beats old), actionable 10 (one specific move today). Reply with JSON only: {"relevance":int,"money":int,"timing":int,"actionable":int,"why_it_matters":"two short plain lines","suggested_move":"one specific move, or none if total under 50"}"""

def llm_provider():
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("USE_GEMINI_CONNECTOR"): return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"): return "anthropic"
    if os.environ.get("OPENAI_API_KEY"): return "openai"
    return None

def llm_score(sig, provider):
    prompt = f"Headline: {sig['headline']}\nSource: {sig['source_name']}\nPublished: {sig.get('published')}\nSource text: {sig['what_happened']}"
    if provider == "gemini":
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        body = {"systemInstruction": {"parts": [{"text": LLM_SYSTEM}]},
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
        headers = {"content-type": "application/json"}
        if os.environ.get("GEMINI_API_KEY"):
            headers["x-goog-api-key"] = os.environ["GEMINI_API_KEY"]
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(), headers=headers)
        if not os.environ.get("GEMINI_API_KEY"):
            import sys
            sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
            from dynamic_credentials import add_surrogate_to_request
            add_surrogate_to_request(req, "custom.gemini", allowed_hosts=["generativelanguage.googleapis.com"])
        with urllib.request.urlopen(req, timeout=60) as r: resp = json.load(r)
        text = "".join(part.get("text","") for part in resp["candidates"][0]["content"]["parts"])
    elif provider == "anthropic":
        model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
        body = {"model": model, "max_tokens": 400, "system": LLM_SYSTEM,
                "messages": [{"role": "user", "content": prompt}]}
        req = urllib.request.Request("https://api.anthropic.com/v1/messages",
            data=json.dumps(body).encode(), headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r: resp = json.load(r)
        text = "".join(b.get("text","") for b in resp.get("content", []))
    else:
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        body = {"model": model, "messages": [
            {"role": "system", "content": LLM_SYSTEM},
            {"role": "user", "content": prompt}]}
        req = urllib.request.Request("https://api.openai.com/v1/chat/completions",
            data=json.dumps(body).encode(), headers={
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r: resp = json.load(r)
        text = resp["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    d = json.loads(m.group(0))
    rel = max(0, min(40, int(d["relevance"]))); money = max(0, min(30, int(d["money"])))
    timing = max(0, min(20, int(d["timing"]))); act = max(0, min(10, int(d["actionable"])))
    return rel, money, timing, act, clean(d.get("why_it_matters",""))[:300], clean(d.get("suggested_move",""))[:300], model

def why_keyword(sig, total):
    if total < 50: return ""
    return "Keyword scorer: headline and summary hit agency, RevOps or money terms. Read the source before acting."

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
    ap.add_argument("--scorer", choices=["auto","keyword","llm"], default="auto",
                    help="auto: LLM if GEMINI_API_KEY/ANTHROPIC_API_KEY/OPENAI_API_KEY set, else keyword")
    ap.add_argument("--llm-limit", type=int, default=25,
                    help="max signals sent to the LLM, best keyword candidates first")
    ap.add_argument("--log-outcome", nargs=2, metavar=("SIGNAL_ID","OUTCOME"),
                    help="record what happened after acting on a signal, then exit")
    ap.add_argument("--set-status", choices=["new","approved","done","skipped"],
                    help="with --log-outcome, also set status (default done)")
    args = ap.parse_args()
    now = datetime.now(timezone.utc)
    sources = json.loads(Path(args.sources).read_text())
    ledger_path = Path(args.ledger); rows, seen = load_ledger(ledger_path)
    if args.log_outcome:
        sid, outcome = args.log_outcome; found = 0
        for r in rows:
            if r.get("signal_id") == sid:
                r["outcome"] = outcome; r["status"] = args.set_status or "done"; found += 1
        if not found:
            print(f"no signal with id {sid} in {ledger_path}"); return 1
        with ledger_path.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
        print(f"outcome logged for {sid}: status={args.set_status or 'done'}")
        return 0
    signals, failures = [], []
    if args.sample:
        signals = parse_feed(Path(args.sample).read_bytes(), "Sample feed")
    else:
        for s in sources:
            try:
                req = urllib.request.Request(s["url"], headers={"User-Agent":"AI-GTM-Signal-Agent/2.0"})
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
    fresh = []
    for sig in signals:
        if sig["source_url"] in seen: continue
        seen.add(sig["source_url"]); fresh.append(sig)
    provider = llm_provider() if args.scorer in ("auto","llm") else None
    if args.scorer == "llm" and not provider:
        failures.append("LLM scorer requested but no GEMINI_API_KEY, ANTHROPIC_API_KEY or OPENAI_API_KEY in environment; keyword scorer used")
    # Keyword pre-score everything; LLM re-scores only the best candidates,
    # so a run never sends hundreds of signals to a paid API.
    prescored = sorted(fresh, key=lambda s: -sum(score(s, now)))
    llm_urls = {s["source_url"] for s in prescored[:args.llm_limit]} if provider else set()
    scorer_label = "keyword (deterministic, no API key used)"
    llm_done = 0
    new_rows = []
    for sig in fresh:
        rel, money, timing, act = score(sig, now); total = rel+money+timing+act
        why, mv = why_keyword(sig, total), move(sig, total)
        if sig["source_url"] in llm_urls:
            try:
                rel, money, timing, act, why, mv, model = llm_score(sig, provider)
                total = rel+money+timing+act; llm_done += 1
                scorer_label = f"LLM ({provider}, {model}) on top {args.llm_limit} keyword candidates, keyword for the rest"
                if total < 50: mv = "none"
            except Exception as e:
                failures.append(f"LLM scoring failed for '{sig['headline'][:60]}': {type(e).__name__} {e}; keyword score kept")
        row = {k:"" for k in FIELDS}
        row.update({"signal_id":now.strftime("%Y%m%d")+"-"+slug(sig["headline"]),
          "date_found":now.date().isoformat(),"source_name":sig["source_name"],
          "source_url":sig["source_url"],"headline":sig["headline"],
          "what_happened":sig["what_happened"],"score_relevance":rel,"score_money":money,
          "score_timing":timing,"score_actionable":act,"score_total":total,
          "why_it_matters":why,"suggested_move":mv,
          "status":"new" if total>=50 else "skipped","outcome":"","notes":""})
        new_rows.append(row)
    if provider and llm_done == 0 and fresh:
        scorer_label = "keyword (LLM was configured but every LLM call failed, see failures)"
    rows += new_rows
    with ledger_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    # Brief shows everything that passed today, not just this run's new rows,
    # so a second run never wipes the morning's signals.
    passed = sorted([r for r in rows if r.get("date_found")==now.date().isoformat()
                     and int(r["score_total"])>=50],
                    key=lambda r:-int(r["score_total"]))[:10]
    lines = [f"# Morning brief, {now.date().isoformat()}","",
      f"New signals checked: {len(new_rows)}. Passed 50: {len(passed)}.",
      f"Scorer: {scorer_label}.",""]
    if failures:
        lines += ["Source failures, named not hidden:"]+[f"- {x}" for x in failures]+[""]
    if not passed: lines.append("Nothing passed the bar today. That is a valid brief.")
    for r in passed:
        lines += [f"## {r['score_total']}/100. {r['headline']}",
          f"Source: {r['source_name']}. {r['source_url']}",
          f"Scores: relevance {r['score_relevance']}/40, money {r['score_money']}/30, timing {r['score_timing']}/20, actionable {r['score_actionable']}/10",
          f"What happened: {r['what_happened'] or 'See source.'}",
          f"Why it matters: {r['why_it_matters'] or 'See source.'}",
          f"Your move: {r['suggested_move']}",
          f"Status: {r['status']}. Signal ID: {r['signal_id']}",""]
    Path(args.brief).write_text("\n".join(lines),encoding="utf-8")
    print(f"checked={len(new_rows)} passed={len(passed)} failures={len(failures)} brief={args.brief}")
    return 0

if __name__ == "__main__": sys.exit(main())
