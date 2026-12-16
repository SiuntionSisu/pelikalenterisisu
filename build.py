#!/usr/bin/env python3
"""Rakentaa Sisun pelikalenterin (site/index.html) myClubin .ics-syötteestä.

Käyttö:
    MYCLUB_ICS_URL=... python3 build.py          # hakee syötteen verkosta
    python3 build.py --ics tests/sample.ics      # paikallisesta tiedostosta

Vain Pythonin standardikirjasto. Syötteen osoite on salaisuus: se luetaan
ympäristömuuttujasta eikä sitä koskaan tulosteta tai tallenneta repoon.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo("Europe/Helsinki")

# Värit ryhmille, joita ei ole ryhmat.json-tiedostossa.
FALLBACK_COLORS = [
    "#E4572E", "#2E9E5B", "#F2A900", "#8E44AD", "#D81B60", "#00897B",
    "#6D4C41", "#7CB342", "#5C6BC0", "#FF7043", "#546E7A", "#C0CA33",
    "#0097A7", "#AD1457", "#827717", "#283593", "#BF360C", "#4E342E",
]

# ---------------------------------------------------------------- ICS-luku


def unescape(value):
    return re.sub(r"\\([\\;,nN])",
                  lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


def parse_ics(text):
    """Palauttaa listan tapahtumia: {NIMI: (arvo, parametrit)}."""
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    events, current = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
        elif current is not None and ":" in line:
            head, value = line.split(":", 1)
            name, *params = head.split(";")
            params = dict(p.split("=", 1) for p in params if "=" in p)
            current[name.upper()] = (value, params)
    return events


def parse_time(value, params):
    """Palauttaa (päivä, kellonaika tai None) Helsingin ajassa."""
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return dt.datetime.strptime(value[:8], "%Y%m%d").date(), None
    stamp = dt.datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        stamp = stamp.replace(tzinfo=dt.timezone.utc)
    else:
        try:
            stamp = stamp.replace(tzinfo=ZoneInfo(params.get("TZID", "Europe/Helsinki")))
        except Exception:
            stamp = stamp.replace(tzinfo=TZ)
    stamp = stamp.astimezone(TZ)
    return stamp.date(), stamp.strftime("%H:%M")


# ------------------------------------------------------- henkilötietojen poisto

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"(\+\d{1,3}[\s-]?)?\(?0?\d{2,3}\)?[\s-]?\d{3}[\s-]?\d{2,4}([\s-]?\d{2,4})?")
URL = re.compile(r"https?://\S+")
# Rivit, joilla on tyypillisesti ihmisten nimiä tai yhteystietoja.
PERSONAL_LINE = re.compile(
    r"^\s*(osallistujat|osallistuja|pelaajat|kutsutut|yhteyshenkilö|yhteystiedot|"
    r"vastuuhenkilö|kuljetus|kyydit|ilmoittautuneet|puh|puhelin|sähköposti|email|e-mail)\b",
    re.I)


def clean(text):
    """Poistaa sähköpostit, puhelinnumerot, myClub-linkit ja henkilörivit."""
    out = []
    for line in (text or "").split("\n"):
        if PERSONAL_LINE.match(line):
            continue
        line = EMAIL.sub("", line)
        line = URL.sub(lambda m: "" if "myclub" in m.group(0).lower() else m.group(0), line)
        # Puhelinnumero: vähintään 7 numeroa samassa osumassa.
        line = PHONE.sub(lambda m: "" if len(re.sub(r"\D", "", m.group(0))) >= 7
                         and not re.fullmatch(r"\d{1,2}[:.]\d{2}.*", m.group(0)) else m.group(0), line)
        line = re.sub(r"\s{2,}", " ", line).strip(" ,;-")
        if line:
            out.append(line)
    return "\n".join(out)


def safe_url(value):
    value = (value or "").strip()
    if not value.startswith("https://") or "myclub" in value.lower() or "token" in value.lower():
        return ""
    return value


# ------------------------------------------------------- paikalla ja peliaika

# Kellonaika "9:45", "09:45", "klo 9.45" tai "klo 15" (pisteellinen vain klo-sanan jälkeen,
# jottei päivämäärä 20.12. tulkitu kellonajaksi).
# Kellonaika: "9:45", "09:45", "9.45", "klo 9.45" tai "klo 15". Pisteellinen aika
# ei saa jatkua pisteellä tai numerolla, jottei päivämäärä 20.12.2026 tulkitu
# kellonajaksi.
TIME = re.compile(
    r"(?<![\d:./])(?:"
    r"([01]?\d|2[0-3])[:.]([0-5]\d)(?![\d]|\.\d)"
    r"|klo\s*([01]?\d|2[0-3])(?!\d)(?![:.]\d)"
    r")", re.I)
ARRIVAL = re.compile(r"paikalla|kokoontuminen|saapuminen|saavutaan", re.I)
LAST_GAME = re.compile(r"vika peli|viimeinen peli", re.I)


def times_in(line):
    line = URL.sub("", line)
    return [f"{int(m.group(1) or m.group(3)):02d}:{m.group(2) or '00'}" for m in TIME.finditer(line)]


def arrival_and_game(desc, start):
    """Palauttaa (paikallaoloaika, ensimmäisen pelin alku) kuvauksesta.

    myClubissa tapahtuman alkuaika on yleensä paikallaoloaika. Paikallaoloaika
    otetaan "Paikalla"-riviltä, muuten tapahtuman alusta. Pelin alku on
    kuvauksen seuraava kellonaika paikallaoloajan jälkeen, myös samalta riviltä
    ("Paikalla 9:15, eka peli alkaa klo 10:00").
    """
    arrival, game = start, ""
    lines = (desc or "").split("\n")
    arrival_line = None
    for i, line in enumerate(lines):
        found = times_in(line)
        if ARRIVAL.search(line) and found:
            arrival, arrival_line = found[0], i
            later = [t for t in found[1:] if t > arrival]
            if later:
                return arrival, later[0]
            break
    for i, line in enumerate(lines):
        if i == arrival_line or LAST_GAME.search(line):
            continue
        found = times_in(line)
        if found:
            # Rivin ensimmäinen aika ratkaisee: "Turnaus 8:00-18:00" ei anna peliajaksi 18:00.
            if not arrival or found[0] > arrival:
                game = found[0]
            break
    return arrival, game


# ------------------------------------------------------- ryhmä ja tyyppi

TYPE_RULES = [
    ("Turnaus", r"turnau|\bcup\b|minarit|tournament"),
    ("Harjoitusottelu", r"harjoitusottelu|harjoituspeli|harkkapeli|harkka|practice"),
    ("Sarja tai liiga", r"sarja|liiga|liga\b|league"),
    ("Ottelu", r"ottelu|peli\b|match|game|\bvs\.?\b|\s-\s"),
    ("Harjoitus", r"harjoitu|treeni|training"),
]


def detect_type(text):
    for name, pattern in TYPE_RULES:
        if re.search(pattern, text, re.I):
            return name
    return "Muu"


def norm(text):
    """Vertailumuoto: pienet kirjaimet, ajatusviiva = tavuviiva, ei välejä viivan ympärillä."""
    text = text.lower().replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", re.sub(r"\s*-\s*", "-", text)).strip()


def split_summary(summary):
    """myClubin otsikko on muotoa "<myClub-ryhmä>: <tapahtuman nimi>"."""
    if ":" in summary:
        prefix, rest = summary.split(":", 1)
        return prefix.strip(), rest.strip()
    return "", summary.strip()


def contains(haystack, key):
    return re.search(r"(?<![\w])" + re.escape(norm(key)) + r"(?![\w])", norm(haystack)) is not None


def detect_group(prefix, name, desc, groups):
    """Valitsee ryhmän ryhmat.json-säännöillä.

    1. Kuvauksen rivi "Ryhmä: ..." ratkaisee, jos sellainen on.
    2. Muuten ehdokkaat ovat ryhmät, joiden "myclub"-listassa on otsikon
       etuliite. Niistä valitaan se, jonka tunniste löytyy tapahtuman nimen
       ensimmäisestä osasta (pisin tunniste ensin). Jos mikään ei osu, valitaan
       ehdokas, jolla ei ole tunnisteita (myClub-ryhmän oletus).
    3. Jos etuliitettä ei tunneta, kokeillaan kaikkien ryhmien tunnisteita,
       ja viimeisenä näytetään myClub-ryhmän nimi sellaisenaan.
    """
    m = re.search(r"^\s*(ryhmä|ryhmät|joukkue|group)\s*:\s*(.+)$", desc, re.I | re.M)
    if m:
        explicit = m.group(2).strip()
        for g in groups:
            if any(norm(k) == norm(explicit) for k in [g["nimi"], *g.get("tunnisteet", [])]):
                return g["nimi"]
        return explicit

    # Ryhmät, joilla "aina": true, voittavat myClub-ryhmän.
    for g in groups:
        if g.get("aina") and any(contains(name, k) for k in g.get("tunnisteet", [])):
            return g["nimi"]

    head = name.split(":", 1)[0]  # "T13(BK-46)" ennen sarjan nimeä, ei vastustajia
    candidates = [g for g in groups if any(norm(m) == norm(prefix) for m in g.get("myclub", []))] \
        if prefix else []
    pool = candidates or groups
    keys = sorted(((k, g) for g in pool if not g.get("aina") for k in g.get("tunnisteet", [])),
                  key=lambda kv: -len(kv[0]))
    for key, g in keys:
        if contains(head, key):
            return g["nimi"]
    for g in candidates:
        if not g.get("tunnisteet"):
            return g["nimi"]
    if candidates:
        return candidates[0]["nimi"]
    return prefix or "Muu"


# ------------------------------------------------------- muunnos

def to_records(events, groups):
    records = []
    for ev in events:
        if "DTSTART" not in ev:
            continue
        status = ev.get("STATUS", ("", {}))[0].upper()
        day, start = parse_time(*ev["DTSTART"])
        end = None
        if "DTEND" in ev:
            end_day, end = parse_time(*ev["DTEND"])
            if end_day != day:
                end = None
        summary = unescape(ev.get("SUMMARY", ("", {}))[0])
        desc = unescape(ev.get("DESCRIPTION", ("", {}))[0])
        prefix, name = split_summary(summary)
        location = clean(unescape(ev.get("LOCATION", ("", {}))[0])).replace("\n", ", ")
        arrival, game = arrival_and_game(desc, start) if start else ("", "")
        records.append({
            "d": day.isoformat(),
            "s": arrival or "",
            "k": game,
            "e": end or "",
            "g": detect_group(prefix, name, desc, groups),
            "t": detect_type(unescape(ev.get("CATEGORIES", ("", {}))[0]) + " " + name),
            "n": re.sub(r"\s{2,}", " ", clean(name).replace("\n", " ")) or summary,
            "p": location.split(",")[0].strip(),
            "a": location,
            "i": clean(desc)[:1000],
            "u": safe_url(unescape(ev.get("URL", ("", {}))[0])),
            "x": status == "CANCELLED",
        })
    records.sort(key=lambda r: (r["d"], r["s"] or "00:00", r["g"]))
    return records


def group_colors(records, groups):
    colors = {g["nimi"]: g["vari"] for g in groups if g.get("vari")}
    spare = [c for c in FALLBACK_COLORS if c not in colors.values()] or FALLBACK_COLORS
    for i, name in enumerate(sorted({r["g"] for r in records} - set(colors))):
        colors[name] = spare[i % len(spare)]
    return colors


def render(records, colors, now):
    template = (ROOT / "template.html").read_text(encoding="utf-8")
    data = {
        "events": records,
        "colors": colors,
        "updated": f"{now.day}.{now.month}.{now.year} klo {now:%H:%M}",
        "today": now.date().isoformat(),
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Estetään </script> -katkaisu.
    payload = payload.replace("</", "<\\/")
    return template.replace("/*DATA*/null", payload).replace(
        "{{UPDATED}}", html.escape(data["updated"]))


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sisu-pelikalenteri"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", "replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ics", help="paikallinen .ics-tiedosto (testaukseen)")
    parser.add_argument("--out", default=str(ROOT / "site"))
    args = parser.parse_args()

    if args.ics:
        text = Path(args.ics).read_text(encoding="utf-8")
    else:
        url = os.environ.get("MYCLUB_ICS_URL", "").strip()
        if not url:
            sys.exit("MYCLUB_ICS_URL puuttuu (GitHubissa: Settings > Secrets > Actions).")
        try:
            text = fetch(url)
        except Exception as exc:  # osoitetta ei tulosteta
            sys.exit(f"Syötteen haku epäonnistui: {type(exc).__name__}")
        if "BEGIN:VCALENDAR" not in text:
            sys.exit("Vastaus ei ollut kalenterisyöte.")

    groups = json.loads((ROOT / "ryhmat.json").read_text(encoding="utf-8"))["ryhmat"]
    records = to_records(parse_ics(text), groups)
    colors = group_colors(records, groups)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(render(records, colors, dt.datetime.now(TZ)), encoding="utf-8")
    print(f"Tapahtumia {len(records)}, ryhmiä {len({r['g'] for r in records})}.")


if __name__ == "__main__":
    main()
