import json, re
from pathlib import Path
from urllib.request import Request, urlopen
from html import unescape
from datetime import datetime, timezone

url = "https://t.me/s/brassb2b"
html = urlopen(Request(url, headers={"User-Agent":"Mozilla/5.0"}), timeout=30).read().decode()
posts = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html, re.S)
patterns = {
 "brass_vilayati_local": r"brass\s+vil(?:a|ay|ai)[a-z]*",
 "honey_europe_uk": r"honey\s+europe",
 "honey_gulf": r"honey\s+gulf"
}
path = Path("rates.json")
old = json.loads(path.read_text())
for post in reversed(posts):
    body = unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", post)))
    rates = {}
    for key, pattern in patterns.items():
        m = re.search(pattern + r"[^\n\d]*([\d,]+(?:\.\d+)?)", body, re.I)
        if m:
            rates[key] = float(m[1].replace(",", ""))
    date = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", body)
    if len(rates) != 3 or not date or not all(100 <= v <= 3000 for v in rates.values()):
        continue
    try:
        day, month, year = map(int, date.groups())
        stamp = datetime(year, month, day).date().isoformat()
    except ValueError:
        continue
    if old.get("date") and stamp < old["date"]:
        continue
    if old.get("date") == stamp and old.get("rates") == rates:
        break
    old.update(status="updated", date=stamp, rates=rates, updated_at=datetime.now(timezone.utc).isoformat())
    path.write_text(json.dumps(old, indent=2) + "\n")
    break
else:
    raise SystemExit("No complete dated bulletin found; existing JSON preserved")
