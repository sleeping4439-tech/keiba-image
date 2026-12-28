"""Refresh the public JRA special-race registration feed."""
import json, re, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import requests
from bs4 import BeautifulSoup

BASE = "https://www.jra.go.jp"
MENU = BASE + "/keiba/"
ENDPOINT = BASE + "/JRADB/accessT.html"
FILE = Path("data/special-entries.json")
TRACKS = dict(zip(("01","02","03","04","05","06","07","08","09","10"),
                  ("札幌","函館","福島","新潟","東京","中山","中京","京都","阪神","小倉")))
CODE = re.compile(r"pw03tde00(\d{2})\d{4}(\d{2})(20\d{6})/[0-9A-F]{2}", re.I)
INDEX = re.compile(r"pw03trl00/[0-9A-F]{2}", re.I)
session = requests.Session()
def soup(response):
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser", from_encoding="cp932")

def post(code):
    return soup(session.post(ENDPOINT, data={"CNAME": code}, headers={"Referer": MENU}, timeout=25))

def race_info(a, match):
    track, num, day = match.groups()
    if track not in TRACKS or not 1 <= int(num) <= 12:
        return None
    raw = " ".join(a.stripped_strings)
    name = next(iter(a.stripped_strings), "").strip()
    grade = " ".join(i.get("alt", "") for i in a.select("img"))
    grade = re.search(r"G[ⅠⅡⅢ123]|リステッド", grade)
    if grade:
        name += "（" + grade.group().replace("リステッド","L") + "）"
    dist = re.search(r"(\d{1,2},\d{3}|\d{3,4})\s*メートル\s*(芝|ダート)", raw)
    cls = re.search(r"(?:障害)?[234]歳(?:以上)?(?:[123]勝クラス|オープン)", raw)
    if cls: name += " " + cls.group()
    if dist: name += " " + dist.group(1).replace(",","") + "（" + ("芝" if dist.group(2) == "芝" else "ダ") + "）"
    return {"date":f"{day[:4]}-{day[4:6]}-{day[6:]}","track":TRACKS[track],"number":int(num),"name":name,"code":match.group()}

def identity(r): return (r["date"],r["track"],r["number"])
old = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {"races":[]}
today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
cutoff = (today-timedelta(days=10)).isoformat()
races = {identity(r):r for r in old["races"] if r["date"] >= cutoff}
menu = soup(session.get(MENU, timeout=25))
index = next((m.group() for a in menu.select("a[onclick]") if "特別レース登録馬" in a.get_text() and (m:=INDEX.search(a["onclick"]))), None)
if not index: raise RuntimeError("No special registration index link found")
page = post(index)
found = {}
for a in page.select("a[onclick]"):
    match = CODE.search(a["onclick"])
    if match and (race := race_info(a, match)):
        found[identity(race)] = race
if not found:
    raise RuntimeError("No special registration races listed; keeping previous feed")
errors = []
for key, race in found.items():
    if race["date"] < today.isoformat(): continue
    try:
        time.sleep(1)
        detail = post(race["code"])
        names = list(dict.fromkeys(td.get_text(strip=True) for td in detail.select("td.horse") if td.get_text(strip=True)))
        if not names or len(names)>200: raise RuntimeError("Registration horse table missing or invalid")
        race["entries"] = [{"name":name} for name in names]
        races[key] = race
        print(race["date"],race["track"],race["number"],len(names))
    except Exception as err:
        errors.append(f"{key}: {err}")
        races.setdefault(key,{**race,"entries":[]})
if errors and not any(r["date"] >= today.isoformat() and r.get("entries") for r in races.values()): raise RuntimeError("All horse requests failed: "+"; ".join(errors))
FILE.parent.mkdir(parents=True, exist_ok=True)
FILE.write_text(json.dumps({"schemaVersion":1,"races":sorted(races.values(),key=identity)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
for err in errors: print("Warning:",err)
