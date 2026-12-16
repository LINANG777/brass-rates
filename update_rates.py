import json, re
from pathlib import Path
from urllib.request import Request, urlopen
from html import unescape
from datetime import datetime, timezone

def parse(body):
    body = body.replace("\xa0", " ")
    date = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", body)
    time = re.search(r"\b(\d{1,2}:\d{2})\s*(AM|PM)\b", body, re.I)
    if not date or not time:
        raise ValueError("Missing bulletin date/time")
    stamp = datetime.strptime(".".join(date.groups())+" "+time[1]+" "+time[2].upper(), "%d.%m.%Y %I:%M %p")
    sections = re.split(r"(?im)^\s*📌\s*(?:Delhi|MCX)\b[^\n]*", body)
    if len(sections) != 3:
        raise ValueError("Missing Delhi or MCX")
    rates, indicators = {}, {}
    def get(key, pattern, section):
        m = re.search(r"(?im)^\s*"+pattern+r"\s*:\s*([\d,]+(?:\.\d+)?)([^\n]*)", section)
        if not m:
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
    for key, pattern in {"delhi_honey":"Honey","delhi_local":"Local","copper_armature":"Armature"}.items():
        get(key, pattern, sections[1])
    for key, pattern in {"mcx_copper":"Copper","mcx_zinc":"Zinc","lme_3m":r"(?:📊\s*)?LME\s*3M","usd_inr":r"(?:💰\s*)?\$\s*/\s*₹"}.items():
        get(key, pattern, sections[2])
    disclaimer = re.search(r"(?is)Disclaimer\s*:\s*(.+)$", body)
    terms = [line.strip().lstrip("#").strip() for line in disclaimer[1].splitlines() if line.strip()] if disclaimer else []
    if not terms or not re.search(r"GST\s+Extra", body, re.I):
        raise ValueError("Missing GST or disclaimer")
    source = re.search(r"(?im)^\s*Source\s*:\s*([^\n]+)", body)
    return dict(status="updated",date=stamp.date().isoformat(),time=stamp.strftime("%H:%M"),timezone="Asia/Kolkata",currency="INR",unit="kg",gst_extra=True,rates=rates,indicators=indicators,units={"lme_3m":"not specified in bulletin","usd_inr":"INR per USD"},market_source=source[1].strip() if source else None,terms_and_conditions=terms,original_message=body,source="https://t.me/brassb2b")

def main():
    url = "https://t.me/s/brassb2b"
    html = urlopen(Request(url, headers={"User-Agent":"Mozilla/5.0"}), timeout=30).read().decode()
    posts = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html, re.S)
    path = Path("rates.json")
    old = json.loads(path.read_text())
    for post in reversed(posts):
        body = unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", post)))
        try:
            new = parse(body)
        except ValueError:
            continue
        if (new["date"],new["time"]) < (old.get("date") or "",old.get("time") or ""):
            continue
        if all(old.get(k)==v for k,v in new.items()):
            return
        new["updated_at"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(new, indent=2, ensure_ascii=False)+"\n")
        return
    raise SystemExit("No complete bulletin found; existing JSON preserved")

if __name__ == "__main__":
    main()
