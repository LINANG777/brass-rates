import json, re, time
from pathlib import Path
from urllib.request import Request, urlopen
from html import unescape
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

def parse(body, historical=False):
    body = body.replace("\xa0", " ")
    date = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", body)
    time = re.search(r"\b(\d{1,2}:\d{2})\s*(AM|PM)\b", body, re.I)
    if not date or not time:
        raise ValueError("Missing bulletin date/time")
    stamp = datetime.strptime(".".join(date.groups())+" "+time[1]+" "+time[2].upper(), "%d.%m.%Y %I:%M %p")
    sections = re.split(r"(?im)^\s*(?:📌\s*)?(?:Delhi|MCX)\b[^\n]*", body)
    if len(sections) != 3 and not historical:
        raise ValueError("Missing Delhi or MCX")
    rates, indicators = {}, {}
    def get(key, pattern, section):
        m = re.search(r"(?im)^\s*"+pattern+r"\s*:\s*([\d,]+(?:\.\d+)?)([^\n]*)", section)
        if not m:
            if historical:
                return
            raise ValueError("Missing "+key)
        value = float(m[1].replace(",", ""))
        if value <= 0:
            raise ValueError("Invalid "+key)
        rates[key] = value
        indicators[key] = m[2].strip()
    for key, pattern in {
        "honey_gulf":r"Honey\s+Gulf\.?",
        "honey_europe_uk":r"Honey\s+Europe\s*/\s*U\.?K\.?",
        "brass_vilayati_local":r"Brass\s+Vil[a-z]+\.?\s*\(Local\)",
        "zinc_plant_pass":r"Plant\s+Pass",
        "zinc_99_95":r"Zinc\s+99\.95"
    }.items():
        get(key, pattern, sections[0])
    if not historical or len(sections) == 3:
        for key, pattern in {"delhi_honey":"Honey","delhi_local":"Local","copper_armature":"Armature"}.items():
            get(key, pattern, sections[1])
        for key, pattern in {"mcx_copper":"Copper","mcx_zinc":"Zinc","usd_inr":r"(?:💰\s*)?\$\s*/\s*₹"}.items():
            get(key, pattern, sections[2])
    disclaimer = re.search(r"(?is)Disclaimer\s*:\s*(.+)$", body)
    terms = [line.strip().lstrip("#").strip() for line in disclaimer[1].splitlines() if line.strip()] if disclaimer else []
    if not all(k in rates for k in ("honey_gulf","honey_europe_uk","brass_vilayati_local")):
        raise ValueError("Missing Jamnagar brass rates")
    if not historical and (not terms or not re.search(r"GST\s+Extra", body, re.I)):
        raise ValueError("Missing GST or disclaimer")
    source = re.search(r"(?im)^\s*Source\s*:\s*([^\n]+)", body)
    return dict(status="updated",date=stamp.date().isoformat(),time=stamp.strftime("%H:%M"),timezone="Asia/Kolkata",currency="INR",unit="kg",gst_extra=bool(re.search(r"GST\s+Extra",body,re.I)) if not historical else (True if re.search(r"GST\s+Extra",body,re.I) else None),rates=rates,indicators=indicators,units={"usd_inr":"INR per USD"},market_source=source[1].strip() if source else None,terms_and_conditions=[re.sub(r"(?i)brass\s*b2b(?:\s+rate\s+bulletin)?", "", t).strip() for t in terms])


def parse_delhi(body):
    body = body.replace("*", "").replace("\xa0", " ")
    if not re.search(r"DELHI\s+METAL\s+MARKET\s+RATES", body, re.I):
        return None
    d = re.search(r"\bDate\s*:?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", body, re.I)
    if not d:
        return None
    date = datetime.strptime(re.sub(r"[/-]", ".", d[1]), "%d.%m.%Y").date().isoformat()
    t = re.search(r"\((\d{1,2})[.:](\d{2})\)", body)
    stamp = f"{int(t[1]):02d}:{t[2]}" if t else None
    headings = {"brass":"brass","gunmetal":"gunmetal","ahmedabad rates":"ahmedabad","aluminium":"aluminium","lead":"lead","nickle":"nickel","nickel":"nickel","zinc":"zinc","tin":"tin","cadmium":"cadmium","cast iron":"cast_iron","ss (industrial)":"stainless_steel"}
    categories = {}
    section = None
    def add(label, raw):
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(\+)?(?:\s*/\s*(\d+(?:\.\d+)?))?", raw)
        if not m:
            return
        lo = float(m[1])
        hi = float(m[3]) if m[3] else (None if m[2] else lo)
        if hi is not None and hi < lo:
            return
        categories.setdefault(section, {})[re.sub(r"[^a-z0-9]+","_",label.lower()).strip("_")] = {"min_price":lo,"max_price":hi,"display":raw}
    for line in body.splitlines():
        line = line.strip().replace("–","-").replace("＋","+")
        key = line.lower().rstrip(":").strip()
        if key in headings:
            section = headings[key]
            continue
        single = re.fullmatch(r"(Tin|Cadmium)\s+([\d.+/]+)",line,re.I)
        if single:
            section = headings[single[1].lower()]
            add("rate",single[2])
            continue
        if not section:
            continue
        if section == "aluminium" and re.match(r"Purja\s*\d",line,re.I):
            for m in re.finditer(r"(Purja|Imp)\s*([\d.+/]+)",line,re.I):
                add(m[1],m[2])
            continue
        if section == "stainless_steel":
            m = re.fullmatch(r"(304|316)\s*:\s*(\d+)\s*/?\s*plate\s*cut(?:ting)?\s*(\d+)",line,re.I)
            if m:
                add(m[1],m[2]); add(m[1]+" plate cut",m[3]); continue
        m = re.fullmatch(r"(.+?)(?:\s*:\s*|\s+)(\d+(?:\.\d+)?\s*\+?(?:\s*/\s*\d+(?:\.\d+)?)?)",line)
        if m:
            add(m[1].rstrip(":").strip(),re.sub(r"\s+","",m[2]))
    if "brass" not in categories or len(categories) < 3:
        print(f"Delhi bulletin rejected {date}: categories {list(categories)}")
        return None
    print(f"Delhi bulletin accepted {date}: categories {list(categories)}")
    return {"date":date,"time":stamp,"categories":categories}

def update_delhi(old, today, cutoff):
    previous = old.get("delhi_metal_market", {})
    history = {(x["date"],x.get("time") or ""):x for x in previous.get("history",[]) if x["date"] >= cutoff}
    cursor = None
    for _ in range(10 if not previous else 10):
        url = "https://t.me/s/allmetalsscraprates" + ("?before="+str(cursor) if cursor else "")
        html = urlopen(Request(url,headers={"User-Agent":"Mozilla/5.0","Cache-Control":"no-cache"}),timeout=30).read().decode()
        dates = []
        for post in re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',html,re.S):
            body = unescape(re.sub(r"<[^>]+>","",re.sub(r"<br\s*/?>","\n",post)))
            try:
                record = parse_delhi(body)
            except ValueError:
                continue
            if record and cutoff <= record["date"] <= today.isoformat():
                dates.append(record["date"])
                history[(record["date"],record.get("time") or "")] = record
        ids = [int(x) for x in re.findall(r'data-post="[^"]+/(\d+)"',html)]
        if not ids or (cursor is not None and min(ids)>=cursor) or (dates and min(dates)<(cutoff if not previous else (today-timedelta(days=29)).isoformat())):
            break
        cursor = min(ids)
    records = [history[k] for k in sorted(history)]
    print(f"Delhi records collected: {len(records)}")
    if not records:
        return previous
    result = dict(records[-1],currency="INR",history_years=5,history=records)
    if all(previous.get(k)==v for k,v in result.items()):
        return previous
    result["updated_at"] = datetime.now(timezone.utc).isoformat()
    return result


def main():
    url = "https://t.me/s/brassb2b"
    path = Path("rates.json")
    old = json.loads(path.read_text())
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    try:
        cutoff = today.replace(year=today.year-5).isoformat()
    except ValueError:
        cutoff = today.replace(year=today.year-5, day=28).isoformat()
    backfill = not old.get("history_recovery_v3_complete", False)
    scan_cutoff = cutoff if backfill else (today-timedelta(days=29)).isoformat()
    keys = ("date","time","rates","indicators","terms_and_conditions","market_source","gst_extra")
    def clean(record):
        return {k:record[k] for k in keys if k in record}
    history = {}
    for record in old.get("history", []) + [old]:
        if record.get("date") and record.get("time") and all(k in record.get("rates",{}) for k in ("honey_gulf","honey_europe_uk","brass_vilayati_local")):
            history[(record["date"],record["time"])] = clean(record)
    cursor = None
    backfill_complete = False
    for _ in range(2500 if backfill else 60):
        page = url + ("?before="+str(cursor) if cursor else "")
        for attempt in range(3):
            try:
                html = urlopen(Request(page, headers={"User-Agent":"Mozilla/5.0", "Cache-Control":"no-cache"}), timeout=30).read().decode()
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
        posts = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html, re.S)
        dates = []
        for post in posts:
            body = unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", post)))
            try:
                new = parse(body)
            except ValueError as exc:
                try:
                    new = parse(body, historical=True)
                    if new["date"] >= "2026-05-05" and not all(k in new["rates"] for k in ("honey_gulf","honey_europe_uk","brass_vilayati_local")):
                        raise ValueError("Incomplete Jamnagar bulletin")
                except ValueError:
                    new = None
                if new is None:
                    if re.search(r"Brass\s+Vil|Honey\s+Gulf", body, re.I):
                        print(f"::warning::Bulletin parse failed: {exc}")
                    continue
            print(f"Accepted Jamnagar bulletin: {new['date']} {new['time']} ({len(new['rates'])} rates)")
            dates.append(new["date"])
            if cutoff <= new["date"] <= today.isoformat():
                key = (new["date"],new["time"])
                if key not in history or len(new["rates"]) >= len(history[key]["rates"]):
                    history[key] = clean(new)
        ids = [int(x) for x in re.findall(r'data-post="[^"]+/(\d+)"',html)]
        if not ids or (dates and min(dates)<scan_cutoff):
            backfill_complete = bool(dates and min(dates)<scan_cutoff) or bool(cursor and not ids)
            break
        next_cursor = min(ids)
        if backfill:
            print(f"Historical scan cursor: {next_cursor}; records: {len(history)}")
        if cursor is not None and next_cursor >= cursor:
            break
        cursor = next_cursor
    records = [v for k,v in sorted(history.items()) if cutoff <= k[0] <= today.isoformat()]
    if not records:
        raise SystemExit("No complete recent bulletin; existing data preserved")
    if records[-1]["date"] != today.isoformat():
        print(f"::warning::No complete bulletin for today; latest available date: {records[-1]['date']}")
    else:
        print(f"Latest bulletin: {records[-1]['date']} {records[-1]['time']} IST")
    result = dict(records[-1],status="updated",timezone="Asia/Kolkata",currency="INR",unit="kg",units={"usd_inr":"INR per USD"},history_days=(today-datetime.fromisoformat(cutoff).date()).days+1,history_years=5,history_backfill_complete=old.get("history_backfill_complete",False) or (backfill and backfill_complete),history_recovery_v2_complete=old.get("history_recovery_v2_complete",False) or (backfill and backfill_complete),history_recovery_v3_complete=old.get("history_recovery_v3_complete",False) or (backfill and backfill_complete),history=records)
    try:
        delhi = update_delhi(old, today, cutoff)
    except Exception as exc:
        print(f"::warning::Delhi update failed: {type(exc).__name__}")
        delhi = old.get("delhi_metal_market", {})
    if delhi:
        result["delhi_metal_market"] = delhi
    if any("brassb2b" in json.dumps(v).lower() for v in result.values()):
        raise SystemExit("Branding detected; refusing publication")
    if all(old.get(k)==v for k,v in result.items()) and set(old)==set(result)|{"updated_at"}:
        return
    result["updated_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")

if __name__ == "__main__":
    main()
