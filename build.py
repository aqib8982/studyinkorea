#!/usr/bin/env python3
"""Build the Study In Korea site.

Reads data/programs.json, data/site.json and src/, writes the finished site to dist/.
Uses only the Python standard library, so it runs on any Mac with Python 3:

    python3 build.py

Image conversion (WebP) and font subsetting are separate one-off steps in
tools/prepare_assets.py; their output is committed in src/assets/.
"""
import datetime
import hashlib
import html
import json
import re
import shutil
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
TPL = SRC / "templates"
DIST = ROOT / "dist"
SITE_URL = "https://www.aqibinkorea.com/"

CATEGORIES = [("bachelors", "Bachelors"), ("masters", "Masters"), ("phd", "PhD")]


# ---------------------------------------------------------------- helpers
def esc(s):
    """Escape text for HTML (keeps quotes readable; we escape them only in attributes)."""
    return html.escape(s, quote=False)


def attr(s):
    return html.escape(s, quote=True)


def tpl(name, **values):
    text = (TPL / name).read_text(encoding="utf-8")
    return fill(text, values, name)


def fill(text, values, name="template"):
    def rep(m):
        key = m.group(1)
        if key not in values:
            raise KeyError(f"{name}: no value for {{{{{key}}}}}")
        return str(values[key])
    return re.sub(r"\{\{(\w+)\}\}", rep, text)


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def nice_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def long_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def short_level(level):
    """First line of a level name: 'Masters\\n(1 day class per week)' -> 'Masters'."""
    return level["name"].split("\n")[0]


# ---------------------------------------------------------------- data
def load():
    programs = json.loads((ROOT / "data/programs.json").read_text(encoding="utf-8"))
    # National universities researched from their official guidelines (since 2026-11-22), shown
    # after the owner's own list; each carries its sources and the date it was checked.
    nat = ROOT / "data/national.json"
    if nat.exists():
        N = json.loads(nat.read_text(encoding="utf-8"))
        for u in N["universities"]:
            programs["universities"].append(dict(u, national=True, checked=N["checked"], usd_rate=N["usd_rate"]))
    site = json.loads((ROOT / "data/site.json").read_text(encoding="utf-8"))
    latest = ROOT / "data/latest_videos.json"  # filled every night by tools/fetch_videos.py
    store = json.loads(latest.read_text(encoding="utf-8")) if latest.exists() else {"videos": []}
    own = store.get("overrides", {})  # the owner's own headline for a video always wins
    hide = set(store.get("hidden", []))  # any video the owner hides
    # {"old id": "new id"}: a re-uploaded video. Once the new one has been fetched (it is public),
    # it takes the old one's place in "featured" and the old one is no longer shown.
    present = {v["id"] for v in store["videos"]}
    swaps = {old: new for old, new in store.get("replaced_by", {}).items() if new in present}
    site["featured"] = [swaps.get(i, i) for i in site.get("featured", [])]
    hide |= set(swaps)
    shorts = {v["id"] for v in store["videos"] if "/shorts/" in v["url"]}
    shorts |= {v["youtube_id"] for v in site["videos"] if "/shorts/" in v["url"]}

    def is_clip(v):  # same rule as clip_of() in tools/fetch_videos.py, decided here at every build
        if "/shorts/" not in v["url"]:
            return False
        links = re.findall(r"(?:youtu\.be/|watch\?v=|/live/)([\w-]{11})", v.get("youtube_description", ""))
        return any(i != v["id"] and i not in shorts for i in links)
    site["latest"] = [dict(v, title=own.get(v["id"], v["title"])) for v in store["videos"]
                      if not v.get("clip_of") and not is_clip(v) and v["id"] not in hide]
    links = ROOT / "data/apply_links.json"  # official application links, checked by hand
    site["apply"] = json.loads(links.read_text(encoding="utf-8")) if links.exists() else {}
    return programs, site


def all_programs(data):
    for u in data["universities"]:
        for lv in u["levels"]:
            for p in lv["programs"]:
                yield u, lv, p


def first_deadline(level):
    return level["deadlines"][0] if level["deadlines"] else None


def level_intake(data, lv):
    """The intake a level's deadline is for: its own "intake", else the sheet's (March 2027)."""
    return lv.get("intake") or data["intake"]


def intakes(data, levels=None):
    """Every intake in use, earliest first, e.g. ["March 2027", "September 2027"]."""
    levels = levels if levels is not None else [lv for u in data["universities"] for lv in u["levels"]]
    return sorted({level_intake(data, lv) for lv in levels}, key=lambda s: datetime.datetime.strptime(s, "%B %Y"))


def intakes_text(names):
    """"March & September 2027"."""
    years = {n.split()[1] for n in names}
    return " & ".join(n.split()[0] for n in names) + " " + years.pop() if len(years) == 1 else " & ".join(names)


def uni_deadlines(data, uni):
    """[(intake, first deadline, levels, opening date)] for a university, latest intake first. Levels whose
    applications open on a day of their own get their own row, so a card never hides a later round."""
    out = []
    for name in reversed(intakes(data, uni["levels"])):
        lvs = [lv for lv in uni["levels"] if level_intake(data, lv) == name and first_deadline(lv)]
        rows = {}
        for lv in lvs:
            rows.setdefault(lv.get("opens"), []).append(lv)
        out += sorted(((name, min(first_deadline(lv) for lv in g), g, op) for op, g in rows.items()), key=lambda r: r[1])
    return out


# ---------------------------------------------------------------- small parts
def logo(uni, extra=""):
    cls = f"logo {extra} lg-{uni['slug']}".replace("  ", " ") if extra else f"logo lg-{uni['slug']}"
    return f'<span class="{cls}" role="img" aria-label="{attr(uni["name"])} logo"></span>'


def city(uni):
    return f'<p class="city">{esc(uni["city"])}</p>'  # English only (owner, 2026-11-22)


def opens_line(opens):
    """"Applications open March 9, 2027", until the day before; site.js hides it from the opening day."""
    if not opens or opens <= datetime.date.today().isoformat():
        return ""
    last = datetime.date.fromisoformat(opens) - datetime.timedelta(days=1)
    return f'<span class="opn" data-until="{last}">Applications open {long_date(opens)}</span>'


def deadline_td(iso, intake, degrees="", opens=None):
    if not iso:
        return ""
    return (f'<p class="td"><span class="lbl">{esc(degrees + " deadline" if degrees else "Deadline")}</span>'
            f'<span class="itk">{esc(intake)} intake</span>'
            f'<span class="dl" data-date="{iso}">{nice_date(iso)}</span>{opens_line(opens)}</p>')


def names_summary(programs, limit=3):
    names = [p["name"] for p in programs[:limit]]
    more = " and more" if len(programs) > limit else ""
    return esc(", ".join(names)) + more


def uni_tile_deadlines(data, uni):
    """One deadline per intake; the degrees are named only when a university has more than one intake."""
    rows = uni_deadlines(data, uni)
    return "".join(deadline_td(dl, name, ", ".join(short_level(lv) for lv in lvs) if len(rows) > 1 else "", op)
                   for name, dl, lvs, op in rows)


def home_groups(data):
    """Home's universities by intake. One with two intakes sits once, under its later intake, showing both deadlines.
    site.js moves a group whose deadlines have all passed below one that is still open."""
    out = []
    for name in intakes(data):
        unis = [u for u in data["universities"] if intakes(data, u["levels"])[-1] == name]
        if unis:
            tiles = "".join(uni_row(data, u) for u in unis)
            out.append(f'<section class="igroup"><h3 class="subh">{esc(name)} intake</h3>'
                       f'<div class="ulist ugrid" data-passed-last>{tiles}</div>'
                       f'<p class="umore"><button type="button" class="btn" hidden>Show all {len(unis)} universities'
                       f'<span class="vh"> for {esc(name)}</span></button></p></section>')
    return "".join(out)


def uni_tile(data, uni):
    progs = [p for lv in uni["levels"] for p in lv["programs"]]
    chips = "".join(f"<li>{esc(short_level(lv))}</li>" for lv in uni["levels"])
    badge = f'<p class="natb">{esc(uni.get("kind", "National university"))}</p>' if uni.get("national") else ""
    return (f'<a class="tile ucard" href="#uni-{uni["slug"]}">{logo(uni)}{city(uni)}{badge}'
            f'<h3>{esc(uni["name"])}</h3>'
            f'<ul class="lvchips" aria-label="Degree levels">{chips}</ul>'
            f'<p class="tm"><b>{plural(len(progs), "course")}</b> including {names_summary(progs)}</p>'
            f'{uni_tile_deadlines(data, uni)}<span class="ubtn">Explore Details</span></a>')


def uni_row(data, uni):
    """Home: one university as a row with the same facts as its card."""
    progs = [p for lv in uni["levels"] for p in lv["programs"]]
    chips = "".join(f"<li>{esc(short_level(lv))}</li>" for lv in uni["levels"])
    badge = f'<p class="natb">{esc(uni.get("kind", "National university"))}</p>' if uni.get("national") else ""
    return (f'<a class="urow" href="#uni-{uni["slug"]}"><span class="ulogo">{logo(uni)}</span>'
            f'<div class="umain"><h3>{esc(uni["name"])}</h3>{city(uni)}{badge}</div>'
            f'<div class="uinfo"><ul class="lvchips" aria-label="Degree levels">{chips}</ul>'
            f'<p class="tm"><b>{plural(len(progs), "course")}</b> including {names_summary(progs)}</p></div>'
            f'<div class="udl">{uni_tile_deadlines(data, uni)}</div></a>')


def next_deadlines(data, show=5):
    """Home's first screen: deadlines still ahead, nearest first. site.js drops those that pass."""
    today, rows = datetime.date.today().isoformat(), {}
    for u in data["universities"]:
        for lv in u["levels"]:
            d = first_deadline(lv)
            if d and d >= today:
                r = rows.setdefault((d, u["name"]), [u, [], lv.get("opens")])
                r[1].append(short_level(lv))
    out = []
    for n, ((d, _), (u, levels, opens)) in enumerate(sorted(rows.items(), key=lambda x: x[0])):
        names = list(dict.fromkeys(levels))
        href = f'#uni-{u["slug"]}'
        hide = " hidden" if n >= show else ""
        xt = ' class="xt"' if n >= 3 else ""
        out.append(f'<li{xt}{hide}><a href="{href}"><span class="ulogo">{logo(u)}</span><span class="nm"><b>{esc(u["name"])}</b>'
                   f'<i>{esc(", ".join(names))}</i>{opens_line(opens)}</span>'
                   f'<span class="dl" data-date="{d}">{nice_date(d)}</span></a></li>')
    return "".join(out)


def degree_tiles(data):
    out = []
    for key, label in CATEGORIES:
        unis = [u for u in data["universities"] if any(key in lv["categories"] for lv in u["levels"])]
        n = sum(len(lv["programs"]) for u in unis for lv in u["levels"] if key in lv["categories"])
        out.append(f'<a class="tile big" href="#{key}"><h3>{label}</h3>'
                   f'<p class="tm">{plural(len(unis), "university").replace("universitys", "universities")}</p>'
                   f'<p class="tm">{plural(n, "course")}</p><span class="go">View {label}</span></a>')
    return "".join(out)


def socials(site, kind):
    s = site["socials"]
    order = ["youtube", "instagram", "tiktok", "facebook"]
    cls = {"youtube": "yt", "instagram": "ig", "tiktok": "tt", "facebook": "fb"}
    if kind == "big":
        return "".join(f'<a class="sb {cls[k]}" href="{attr(s[k]["url"])}"><b>{esc(s[k]["label"])}</b>'
                       f'<i>{esc(s[k]["handle"])}</i></a>' for k in order)
    return "".join(f'<a class="{cls[k]}" href="{attr(s[k]["url"])}">{esc(s[k]["label"])}</a>' for k in order)


# ---------------------------------------------------------------- pages
def page_university(data, uni):
    tiles = []
    for lv in uni["levels"]:
        tiles.append(f'<a class="tile" href="#uni-{uni["slug"]}-{lv["slug"]}"><h3 class="pre">{esc(lv["name"])}</h3>'
                     f'<p class="tm">{plural(len(lv["programs"]), "course")}</p>'
                     f'<p class="tm">{names_summary(lv["programs"])}</p>'
                     f'{deadline_td(first_deadline(lv), level_intake(data, lv), opens=lv.get("opens"))}<span class="go">View courses</span></a>')
    return (f'<section class="page" id="p-uni-{uni["slug"]}" data-nav="universities"><div class="wrap">'
            f'<nav class="crumb" aria-label="Breadcrumb"><a href="#universities">Universities</a><span>{esc(uni["name"])}</span></nav>'
            f'<header class="ph">{logo(uni, "lgc")}{city(uni)}<h1>{esc(uni["name"])}</h1>'
            f'<p class="sub">Choose a degree to see its courses, fees and requirements.</p></header>'
            f'<div class="tiles" data-passed-last>{"".join(tiles)}</div>'
            f'{guide_strip(load_guides(), ["check-a-university", "visa", "cost", "earnings", "language-tests", "dormitory"])}</div></section>')


def prog_cell(p):
    details = "".join(f'<span class="pm">{esc(d)}</span>' for d in p["details"])
    return f'<td class="prog"><span class="pn">{esc(p["name"])}</span>{details}</td>'


def fee_cells(p):
    if p.get("tuition_combined"):
        return f'<td colspan="2" class="fee">{esc(p["tuition_combined"])}</td>'
    return f'<td class="fee">{esc(p["tuition_krw"] or "—")}</td><td class="fee">{esc(p["tuition_usd"] or "—")}</td>'


def fact_value(entries):
    out = []
    for e in entries:
        if "krw" in e or "usd" in e:
            for unit, key in (("KRW", "krw"), ("USD (Approx.)", "usd")):
                out.append(f'<p class="v"><span class="unit">{unit}</span>{esc(e.get(key) or "—")}</p>')
        else:
            out.append(f'<p class="v">{esc(e.get("value") or "—")}</p>')
    return "".join(out)


def fact(label, entries, wide=False, note=""):
    note = f'<p class="kuacnote">{esc(note)}</p>' if note else ""
    return f'<div class="fact {"wide" if wide else ""}"><dt>{esc(label)}</dt><dd>{fact_value(entries)}{note}</dd></div>'


def national_sources(uni):
    """For researched universities: where every figure on the page comes from."""
    if not uni.get("national"):
        return ""
    src = "".join(f'<li><a href="{attr(x["url"])}">{esc(x["name"])}</a></li>' for x in uni.get("sources", []))
    return (f'<div class="gsrc natsrc"><h2>Sources</h2><ul>{src}</ul>'
            f'<p>From the university\'s official guideline, checked {nice_date(uni["checked"])}. '
            f'USD figures are approximate, at 1 USD = {uni["usd_rate"]:,} KRW. '
            f'Fees and rules can change, so confirm on the university\'s site before you apply.</p></div>')


def apply_box(site, uni, lv, dl):
    """"Apply now" to the university's own application site, KUAC's portal, or the application
    form(s) the owner gave (data/apply_links.json). When the deadline on this page has passed,
    site.js shows the note and relabels a single button."""
    link = site["apply"].get(uni["slug"], {}).get(lv["slug"])
    if not link:
        return ""
    opens_attr = f' data-opens="{lv["opens"]}"' if lv.get("opens") else ""
    checked = nice_date(link.get("checked") or uni.get("checked") or site["apply"]["checked"])  # an entry may carry its own date  # researched universities carry their own date
    guide = f'<a class="btn" href="{attr(link["guide"])}">Admission guide</a>' if link.get("guide") else ""
    forms = link.get("forms")
    if forms:  # one form per program track, e.g. "EAP + Bachelor" and "Bachelor"
        head = f'Apply to {esc(uni["name"])} through KUAC'
        text = ('This university\'s admission is handled by KUAC (Korean Universities Admission Center). '
                'Fill in the online application form yourself. You need to be signed in to a Google account.')
        buttons = "".join(f'<a class="btn{" red" if k == 0 else ""}" href="{attr(f["url"])}">'
                          f'Apply: {esc(f["label"])}</a>' for k, f in enumerate(forms))
        source = "Application form"
    else:
        if link.get("via") == "kuac":  # admission handled by the university's authorised company
            head = f'Apply to {esc(uni["name"])} through KUAC'
            text = ('This university\'s admission is handled by KUAC (Korean Universities Admission Center). '
                    'The button opens KUAC\'s application portal, where you create a free account and apply yourself.')
            source = "KUAC portal"
        else:
            head = f'Apply directly to {esc(uni["name"])}'
            text = 'The button opens the university\'s own application site, so you can apply yourself.'
            source = "Official link"
        opens = lv.get("opens")  # not open yet: site.js shows this until the day comes
        soon = f'<span class="apsoon">Opens {long_date(opens)}</span>' if opens else ""
        buttons = (f'<a class="btn red" href="{attr(link["apply"])}"><span class="apopen">Apply now</span>{soon}'
                   f'<span class="apclosed">Official application site</span></a>')
    return (f'<div class="apply" data-date="{dl or ""}"{opens_attr}><div class="apt">'
            f'<h2>{head}</h2><p>{text}</p>'
            f'<p class="apshut">The deadline on this page has passed. The university\'s site shows its next intake.</p>'
            f'<p class="apc">{source}, checked {checked}</p></div>'
            f'<div class="apb">{buttons}{guide}</div></div>')


def page_level(data, site, uni, lv):
    L = data["labels"]
    rows = "".join(f"<tr>{prog_cell(p)}{fee_cells(p)}</tr>" for p in lv["programs"])
    f = lv["facts"]
    facts = (fact(L["requirements"], f["requirements"])
             + fact(L["scholarship"], f["scholarship"], wide=True)
             + fact(L["dormitory"], f["dormitory"])
             + fact(L["application_fee"], f["application_fee"])
             + fact(L["enrollment_fee"], f["enrollment_fee"],
                    note=site["kuac_note"] if any("KUAC" in (e.get("value") or "") for e in f["enrollment_fee"]) else "")
             + fact(L["visa_from_korea"], f["visa_from_korea"]))
    dl = first_deadline(lv)
    facts += (f'<div class="fact "><dt>{esc(L["deadline"])}</dt><dd><p class="v dl" data-date="{dl}">{nice_date(dl)}</p>'
              f'<p class="v">{esc(level_intake(data, lv))} intake</p>{opens_line(lv.get("opens"))}</dd></div>'
              if dl else f'<div class="fact "><dt>{esc(L["deadline"])}</dt><dd><p class="v">—</p></dd></div>')
    facts += (f'<div class="fact wa"><dt class="vh">Contact</dt>'  # label for screen readers; keeps the list valid
              f'<dd><a class="wabtn" href="{attr(site["whatsapp"])}">Message me on WhatsApp</a></dd></div>')
    others = [o for o in uni["levels"] if o is not lv]
    sib = ""
    if others:
        sib = ('<p class="sib">Other degrees at this university: '
               + "".join(f'<a href="#uni-{uni["slug"]}-{o["slug"]}">{esc(short_level(o))}</a>' for o in others) + "</p>")
    itk = f'<span class="itk">{esc(level_intake(data, lv))} intake</span>'
    itn = f'<p class="itn">{esc(lv["intake_note"])}</p>' if lv.get("intake_note") else ""
    uhd = (f'<div class="uhd"><span class="lbl">Deadline</span>{itk}<span class="dl" data-date="{dl}">{nice_date(dl)}</span>{opens_line(lv.get("opens"))}{itn}</div>'
           if dl else "")
    return (f'<section class="page" id="p-uni-{uni["slug"]}-{lv["slug"]}" data-nav="universities"><div class="wrap">'
            f'<nav class="crumb" aria-label="Breadcrumb"><a href="#universities">Universities</a>'
            f'<a href="#uni-{uni["slug"]}">{esc(uni["name"])}</a><span>{esc(short_level(lv))}</span></nav>'
            f'<div class="uni"><header class="uh"><div>{logo(uni)}{city(uni)}'
            f'<h1 class="pre">{esc(lv["name"])}<span class="vh"> at </span><span class="at">{esc(uni["name"])}</span></h1></div>{uhd}</header>'
            f'{apply_box(site, uni, lv, dl)}'
            f'<h2 class="ch">Courses <span>{len(lv["programs"])}</span></h2>'
            f'<div class="tw"><table><thead><tr><th rowspan="2">{esc(L["programs"])}</th>'
            f'<th colspan="2">{esc(L["tuition"])}</th></tr><tr><th>KRW</th><th>USD (Approx.)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div><dl class="facts">{facts}</dl></div>'
            f'{national_sources(uni)}'
            f'{guide_strip(load_guides(), ["check-a-university", "visa", "cost", "earnings", "language-tests", "dormitory"])}{sib}</div></section>')


# ---------------------------------------------------------------- guides and search (2026-11-21)
# Topic pages ("Check a university", "Life in Korea") come from data/guides.json, written from
# official sources only, each with its sources and the date they were checked.
def load_guides():
    f = ROOT / "data/guides.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"groups": [], "guides": []}


def drop_expired(h):
    """Leave out dated text (data-until, its last day) once that day has passed. site.js hides it between builds."""
    today = datetime.date.today().isoformat()
    return re.sub(r'<(div|span) data-until="([0-9-]+)">.*?</\1>|<(div) class="gwarn cal" data-until="([0-9-]+)">.*?</div>',
                  lambda m: "" if (m.group(2) or m.group(4)) < today else m.group(0), h, flags=re.S)


def page_guide(G, g, site, thumbs, picture):
    group = next(x for x in G["groups"] if x["key"] == g["group"])

    def figure(f):  # a screenshot of the official source, with the key line highlighted
        return (f'<figure class="gfig">{picture(f["img"], "jpg", alt=f["alt"], extra='loading="lazy"')}'
                f'<figcaption>{f["caption"]}</figcaption></figure>')
    def section(sec):
        h = f'<h2 class="sh">{esc(sec["h"])}</h2>{sec["html"]}' + (figure(sec["figure"]) if sec.get("figure") else "")
        return f'<div data-until="{sec["until"]}">{h}</div>' if sec.get("until") else h
    body = "".join(section(sec) for sec in g.get("sections", []))
    vids = all_videos(site)
    video = ""
    if g.get("video") in vids:
        video = f'<div class="gvid">{video_card(vids[g["video"]], thumbs, " lv", True)}</div>'
    sources = "".join(f'<li><a href="{attr(x["url"])}">{esc(x["name"])}</a></li>' for x in g.get("sources", []))
    rel = [x for x in G["guides"] if x["slug"] in g.get("related", [])]
    related = ('<p class="sib">Related: ' + " ".join(f'<a href="#{x["slug"]}">{esc(x["chip"])}</a>' for x in rel)
               + "</p>") if rel else ""
    if g.get("uni_link"):
        related += '<p class="sibt"><a href="#universities">See universities in South Korea</a></p>'
    n = G.get("notices", {}).get(g.get("notice"))  # a dated notice, gone after its last day
    notice = f'<div class="gwarn cal" data-until="{n["until"]}"><b>{esc(n["h"])}</b> {n["html"]}</div>' if n else ""
    return drop_expired(f'<section class="page" id="p-{g["slug"]}" data-nav="guides"><div class="wrap">'
            f'<nav class="crumb" aria-label="Breadcrumb"><a href="#guides">Guides</a><span>{esc(group["title"])}</span></nav>'
            f'<header class="ph"><h1>{esc(g.get("h1", g["title"]))}</h1><p class="sub">{esc(g["sub"])}</p></header>'
            f'<div class="guide"><div class="qa"><p class="qal">Quick answer</p>{g["quick"]}</div>{notice}'
            f'<div class="story">{body}</div>{video}'
            f'<div class="gsrc"><h2>Sources</h2><ul>{sources}</ul>'
            f'<p>Checked {nice_date(g.get("checked", G["checked"]))}{"; " + esc(g["checked_note"]) if g.get("checked_note") else ""}. Rules change, so confirm with the official source before you act.</p></div>'
            f'</div>{related}</div></section>')


def finder(G, p="f", title="<h2>What do you want to know?</h2>", extra=""):
    """"What do you want to know?" search box and topic groups (Home, and the Guides page with prefix "g")."""
    groups = "".join(
        f'<div class="fg"><h3>{esc(x["title"])}</h3><p>{esc(x["sub"])}</p><div class="fchips">'
        + "".join(f'<a href="#{g["slug"]}">{esc(g["chip"])}</a>' for g in G["guides"] if g["group"] == x["key"])
        + "</div></div>" for x in G["groups"])
    return (f'{title}'
            f'<div class="fsearch" role="search"><label class="vh" for="{p}q">Search this website</label>'
            f'<input id="{p}q" type="search" placeholder="Try: Sejong, part-time job, visa, dormitory" autocomplete="off" '
            f'aria-controls="{p}res" aria-describedby="{p}hint">'
            f'<button type="button" class="btn red" data-go="{p}">Search</button></div>'
            f'<p id="{p}hint" class="vh">Results appear below as you type.</p>'
            f'<ol id="{p}res" class="fres" aria-live="polite"></ol>'
            f'<div class="fgroups">{groups}{extra}</div>')


def page_guides(G):
    basics = ('<div class="fg"><h3>Korea Basics</h3><p>A short general guide for first-time applicants.</p>'
              '<div class="fchips"><a href="#basics">Open Korea Basics</a></div></div>')
    return ('<section class="page" id="p-guides" data-nav="guides"><div class="wrap">'
            '<header class="ph"><h1>Study in Korea Guides</h1><p class="sub">Answers to the questions students ask most, '
            'written from official sources.</p></header>'
            f'<div class="find gpage">{finder(G, "g", "", basics)}</div></div></section>')


def guide_strip(G, slugs):
    """Links from a university page to the guides a student needs before applying."""
    by = {g["slug"]: g for g in G["guides"]}
    labels = {"check-a-university": "Check this university"}
    chips = "".join(f'<a href="#{s}">{esc(labels.get(s, by[s]["title"]))}</a>' for s in slugs if s in by)
    return (f'<div class="gstrip"><h2>Before you apply</h2><div class="fchips">{chips}'
            f'<a href="#guides">All guides</a></div></div>') if chips else ""


def search_index(data, site, G):
    """Everything the Home search box can find: [title, kind, address, extra words]."""
    def plain(h):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()
    out = []
    for g in G["guides"]:
        out.append([g["title"], "Guide", g["slug"], " ".join([g["chip"], g.get("keywords", ""), plain(g["quick"])])])
    for u in data["universities"]:
        out.append([u["name"], "University", f'uni-{u["slug"]}', u["city"]])
        for lv in u["levels"]:
            out.append([f'{u["name"]}: {short_level(lv)}', "Degree", f'uni-{u["slug"]}-{lv["slug"]}',
                        f'{u["city"]} {lv["name"]} scholarship fees deadline apply'])
            for p in lv["programs"]:
                out.append([p["name"], "Course", f'uni-{u["slug"]}-{lv["slug"]}',
                            f'{u["name"]} {short_level(lv)} {" ".join(p.get("details", []))}'])
    for v in all_videos(site).values():
        out.append([v["title"], "Video", "videos", "video youtube"])
    out += [["Universities", "Page", "universities", "all universities list"],
            ["Bachelors", "Page", "bachelors", "undergraduate degree bs ba"],
            ["Masters", "Page", "masters", "graduate degree ms ma mba"],
            ["PhD", "Page", "phd", "doctorate doctoral"],
            ["Courses", "Page", "courses", "programs majors subjects search"],
            ["Korea Basics", "Page", "basics", "academic year semester scholarship money"],
            ["About me", "Page", "about", "aqib who"],
            ["Contact", "Page", "contact", "whatsapp phone message help"]]
    return json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def page_degree(data, key, label):
    tiles = []
    for u in data["universities"]:
        for lv in u["levels"]:
            if key not in lv["categories"]:
                continue
            tiles.append(f'<a class="tile" href="#uni-{u["slug"]}-{lv["slug"]}">{logo(u)}{city(u)}'
                         f'<h3>{esc(u["name"])}</h3><p class="tm pre">{esc(lv["name"])}</p>'
                         f'<p class="tm">{plural(len(lv["programs"]), "course")}</p>'
                         f'{deadline_td(first_deadline(lv), level_intake(data, lv), opens=lv.get("opens"))}<span class="go">View courses</span></a>')
    return (f'<section class="page" id="p-{key}" data-nav="degrees"><div class="wrap">'
            f'<nav class="crumb" aria-label="Breadcrumb"><a href="#degrees">Degrees</a><span>{label}</span></nav>'
            f'<header class="ph"><h1>{label} in South Korea</h1><p class="sub">Universities offering {label} programs for '
            f'{esc(intakes_text(intakes(data, [lv for u in data["universities"] for lv in u["levels"] if key in lv["categories"]])))}. Choose one to see its courses.</p></header>'
            f'<div class="tiles" data-passed-last>{"".join(tiles)}</div>'
            '<p class="sibt">Before you apply: <a href="#visa">student visa</a>, <a href="#cost">cost of living</a> and '
            '<a href="#language-tests">language tests</a>.</p></div></section>')


def fee_summary(p):
    if p.get("tuition_combined"):
        return p["tuition_combined"].replace("\n", " ")
    parts = [x.replace("\n", " ") for x in (p["tuition_krw"], p["tuition_usd"]) if x]
    return " / ".join(parts)


def course_order(lv):
    """Open rounds first (nearest deadline), then rounds not open yet, then passed ones. site.js repeats this by the visitor's date."""
    today, dl, op = datetime.date.today().isoformat(), first_deadline(lv), lv.get("opens")
    if not dl:
        return (3, "")
    return (2, dl) if dl < today else (1, op) if op and op > today else (0, dl)


def course_rows(data):
    rows = []
    for u, lv, p in sorted(all_programs(data), key=lambda x: course_order(x[1])):
        search = " ".join([p["name"] + ("\n" + "\n".join(p["details"]) if p["details"] else ""),
                           u["name"], u["city"], lv["name"]]).lower()
        details = "".join(f'<span class="pm">{esc(d)}</span>' for d in p["details"])
        dl, op = first_deadline(lv), lv.get("opens")
        rows.append(f'<li class="crsi" data-city="{attr(u["city"])}" '
                    + (f'data-date="{dl}" ' if dl else "") + (f'data-opens="{op}" ' if op else "")
                    + f'data-tags="{" ".join(lv["categories"])}" data-t="{esc(search)}">'
                    f'<a class="crs" href="#uni-{u["slug"]}-{lv["slug"]}">'
                    f'<span class="c1"><span class="pn">{esc(p["name"])}</span>{details}</span>'
                    f'<span class="c2"><b>{esc(u["name"])}</b>{esc(short_level(lv))} · {esc(u["city"])}</span>'
                    f'<span class="c3">{esc(fee_summary(p))}</span></a></li>')
    return "".join(rows)


def city_options(data):
    return "".join(f'<option>{esc(c)}</option>' for c in sorted({u["city"] for u in data["universities"]}))


LATEST_ON_PAGE = 6   # newest uploads shown on the Videos page ("Latest videos")
HOME_CARDS = 6       # video cards on Home: the owner's "start here" videos first, then the newest uploads
SUBSCRIBE = "https://www.youtube.com/@aqibinkorea?sub_confirmation=1"  # opens YouTube's subscribe box


def all_videos(site):
    """Every video by id: nightly uploads and hand-written ones, with a short text when there is one."""
    out = {}
    for v in site["videos"]:
        first = re.match(r"\s*<p>(.*?)</p>", v.get("description_html", ""), re.S)  # its opening paragraph
        text = html.unescape(re.sub(r"<[^>]+>", "", first.group(1))).strip() if first else ""
        if text.endswith(":"):  # leads into a list: too little on its own
            text = ""
        out[v["youtube_id"]] = {"id": v["youtube_id"], "title": v["title"], "url": v["url"],
                                "description": text, "published": ""}
    for v in site["latest"]:
        out[v["id"]] = {"id": v["id"], "title": v["title"], "url": v["url"],
                        "description": v.get("description", ""), "published": v.get("published", "")}
    return out


def featured(site):
    """The owner's "start here" order (data/site.json "featured"), skipping ids that are not known."""
    vids = all_videos(site)
    return [vids[i] for i in site.get("featured", []) if i in vids]


def video_card(v, thumbs, extra="", details=False):
    """A card that plays the video in place (site.js swaps the cover for YouTube's player on click),
    with links to comment on it and to subscribe on YouTube. Without scripts the cover opens YouTube."""
    text = ""
    if details:
        date = f'<time datetime="{v["published"]}">{nice_date(v["published"])}</time>' if v["published"] else ""
        desc = f'<span class="lvd">{esc(v["description"])}</span>' if v["description"] else ""
        text = f'<span class="lvt">{date}<b>{esc(v["title"])}</b>{desc}</span>'
    else:
        text = f'<b>{esc(v["title"])}</b>'
    return (f'<div class="vcard{extra}"><a class="vthumb" href="{attr(v["url"])}" data-yt="{attr(v["id"])}" '
            f'aria-label="Play video: {attr(v["title"])}">{thumbs({"youtube_id": v["id"]})}'
            f'<i class="vplay" aria-hidden="true"></i></a>{text}'
            f'<span class="vact"><a href="{attr(v["url"])}">Comment<span class="vlong">&nbsp;on YouTube</span></a>'
            f'<a href="{SUBSCRIBE}">Subscribe</a></span></div>')


HOME_LONG = 3        # long videos under it on Home
PAGE_SHORTS = 20     # Shorts in the sliding row, on Home and the Videos page


def is_short(v):
    return "/shorts/" in v["url"]


def short_card(v, tall):
    """A Short: an upright 9:16 card with the owner's own cover; it plays upright in place too."""
    return (f'<div class="vcard short"><a class="vthumb" href="{attr(v["url"])}" data-yt="{attr(v["id"])}" '
            f'aria-label="Play Short: {attr(v["title"])}">{tall(v["id"])}'
            f'<span class="sbadge" aria-hidden="true">Short</span><i class="vplay" aria-hidden="true"></i></a>'
            f'<b>{esc(v["title"])}</b>'
            f'<span class="vact"><a href="{attr(v["url"])}">Comment</a><a href="{SUBSCRIBE}">Subscribe</a></span></div>')


def split_videos(site):
    """Shorts and long videos, each in the owner's "start here" order first, then newest first."""
    top = featured(site)
    seen = {v["id"] for v in top}
    rest = [v for i, v in all_videos(site).items() if i not in seen and v["published"]]
    rest.sort(key=lambda v: v["published"], reverse=True)
    older = [v for i, v in all_videos(site).items() if i not in seen and not v["published"]]  # hand-written
    ordered = top + rest + older
    return [v for v in ordered if is_short(v)], [v for v in ordered if not is_short(v)]


def shorts_row(shorts, tall, label, tag="h3", cls="vrow"):
    """One sliding line (owner, 2026-12-14): swipe on phones, arrow buttons everywhere (site.js shows
    them and the "1-5 of 11" count); without scripts the row still scrolls sideways."""
    return (f'<div class="rowhead"><{tag} class="{cls}"><i class="ytic" aria-hidden="true"></i>{label}</{tag}>'
            f'<div class="snav" hidden><span class="scount" aria-live="polite"></span>'
            f'<button type="button" class="sar" data-dir="-1" aria-label="Previous Shorts">&#8249;</button>'
            f'<button type="button" class="sar" data-dir="1" aria-label="Next Shorts">&#8250;</button></div></div>\n'
            f'<div class="shelf" role="list">' + "".join(f'<div role="listitem">{short_card(v, tall)}</div>' for v in shorts) + '</div>')


def video_cards(site, thumbs, tall):
    """Home: a row of Shorts (upright), then the long videos (wide)."""
    shorts, longs = split_videos(site)
    out = [shorts_row(shorts[:PAGE_SHORTS], tall, "Shorts")] if shorts else []
    if longs:
        out.append('<h3 class="vrow"><i class="ytic" aria-hidden="true"></i>Long videos</h3>\n<div class="vgrid long">'
                   + "\n".join("      " + video_card(v, thumbs) for v in longs[:HOME_LONG]) + "\n    </div>")
    return "\n".join(out)


def latest_section(site, thumbs, tall):
    """Videos page: all Shorts in a row (the owner's picks first), then the long videos with details."""
    shorts, longs = split_videos(site)
    out = []
    if shorts:
        out.append(shorts_row(shorts[:PAGE_SHORTS], tall, "Shorts", "h2", "vsh vrow"))
    longs = [v for v in longs if v["published"] or v["id"] in site.get("featured", [])][:LATEST_ON_PAGE]
    if longs:
        out.append('  <h2 class="vsh vrow"><i class="ytic" aria-hidden="true"></i>Long videos</h2>\n  <div class="lvgrid two">\n'
                   + "\n".join("    " + video_card(v, thumbs, " lv", True) for v in longs) + "\n  </div>")
    if out:
        out.append('  <h2 class="vsh">Video guides</h2>')
    return "\n".join(out)


def video_articles(site):
    return "\n".join(f'    <article class="vid"><h3>{esc(v["title"])}</h3>{v["description_html"]}'
                     f'<a class="play" href="{attr(v["url"])}">Watch video</a></article>' for v in site["videos"])


def mascot(prefix, attrs, a11y, face="", neck=""):
    return fill((TPL / "partials/mascot.svg").read_text(encoding="utf-8"),
                {"p": prefix, "attrs": attrs, "a11y": a11y, "face": face, "neck": neck}, "mascot.svg")


# ---------------------------------------------------------------- assets
class Assets:
    """Copies files into dist/ with a content hash in the name, so they can be cached for a year."""

    def __init__(self):
        self.map = {}
        self.manifest = json.loads((SRC / "assets/manifest.json").read_text(encoding="utf-8"))

    def add(self, src, dest_dir):
        src = Path(src)
        data = src.read_bytes()
        h = hashlib.sha256(data).hexdigest()[:10]
        name = f"{src.stem}.{h}{src.suffix}"
        out = DIST / dest_dir / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return f"{dest_dir}/{name}"

    def size(self, rel):
        return self.manifest[rel]

    def asset(self, rel):
        """Copy src/assets/<rel> into dist/assets/ with a hashed name; return its URL."""
        if rel not in self.map:
            self.map[rel] = self.add(SRC / "assets" / rel, str(Path("assets") / Path(rel).parent))
        return self.map[rel]

    def picture(self, stem, fallback, alt, cls=None, extra=""):
        """<picture> with a WebP source, a JPEG/PNG fallback, and the image's real width and height."""
        w, h = self.size(f"{stem}.{fallback}")
        webp, img = self.asset(f"{stem}.webp"), self.asset(f"{stem}.{fallback}")
        c = f'class="{cls}" ' if cls else ""
        extra = f" {extra}" if extra else ""
        return (f'<picture><source srcset="{webp}" type="image/webp">'
                f'<img {c}src="{img}" alt="{attr(alt)}" width="{w}" height="{h}" decoding="async"{extra}></picture>')

    def add_text(self, text, dest_dir, stem, suffix):
        data = text.encode("utf-8")
        h = hashlib.sha256(data).hexdigest()[:10]
        out = DIST / dest_dir / f"{stem}.{h}{suffix}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return f"{dest_dir}/{stem}.{h}{suffix}"


# ---------------------------------------------------------------- main
def build():
    data, site = load()
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    A = Assets()

    # logos: CSS background classes generated from the data (WebP with PNG fallback)
    logo_css = []
    for u in data["universities"]:
        stem = Path(u["logo"]).stem
        w, h = A.size(f"logos/{stem}.png")
        png, webp = A.asset(f"logos/{stem}.png"), A.asset(f"logos/{stem}.webp")
        logo_css.append(f".lg-{u['slug']}{{aspect-ratio:{w}/{h};background-image:url(../{png});"
                        f"background-image:image-set(url(../{webp}) type(\"image/webp\"),url(../{png}) type(\"image/png\"))}}")

    css = ((SRC / "css/fonts.css").read_text(encoding="utf-8") + "\n"
           + (SRC / "css/site.css").read_text(encoding="utf-8") + "\n"
           + "/* university logos (generated from data/programs.json) */\n" + "\n".join(logo_css) + "\n")
    fonts = {}
    for name in re.findall(r"url\(\.\./assets/fonts/([^)]+)\)", css):
        fonts[name] = A.asset(f"fonts/{name}")
    for name, url in fonts.items():
        css = css.replace(f"url(../assets/fonts/{name})", f"url(../{url})")
    css_url = A.add_text(css, "css", "site", ".css")
    js = (SRC / "js/site.js").read_text(encoding="utf-8")

    def thumbs(v):
        return A.picture(f"thumbs/{v['youtube_id']}", "jpg", alt="", extra='loading="lazy" onerror="this.remove()"')

    def tall(vid):  # upright Short cover; the wide one, centred, until the nightly job has made it
        if f"thumbs/{vid}-v.jpg" in A.manifest:
            return A.picture(f"thumbs/{vid}-v", "jpg", alt="", extra='loading="lazy" onerror="this.remove()"')
        return thumbs({"youtube_id": vid})

    portrait = A.picture("photos/portrait", "jpg", alt="Portrait of Muhammad Aqib Khan in a navy suit", cls="me")
    contact_photo = A.picture(f"photos/{site['contact_photo']}", "jpg", alt="Muhammad Aqib Khan", cls="ava")

    n_courses = sum(1 for _ in all_programs(data))
    common = {
        "bank_note": esc(site["bank_note"]),
        "kuac_note": esc(site["kuac_note"]),
        "phone": esc(site["phone"]),
        "phone_tel": "+" + re.sub(r"\D", "", site["phone"]),
        "whatsapp": attr(site["whatsapp"]),
        "youtube": attr(site["socials"]["youtube"]["url"]),
    }
    G = load_guides()
    pages = [
        tpl("home.html", **common, finder='<div class="band find"><div class="wrap">' + finder(G) + '</div></div>',
            n_unis=len(data["universities"]), n_courses=n_courses, intake=esc(intakes_text(intakes(data))),
            uni_groups=home_groups(data),
            degree_tiles=degree_tiles(data), portrait=portrait,
            avatar=A.picture("photos/portrait", "jpg", alt=""), next_deadlines=next_deadlines(data),
            video_cards=video_cards(site, thumbs, tall), socials_lite=socials(site, "lite")),
        tpl("universities.html", uni_tiles="".join(uni_tile(data, u) for u in data["universities"])),
        tpl("degrees.html", degree_tiles=degree_tiles(data)),
        tpl("courses.html", city_options=city_options(data), course_rows=course_rows(data)),
    ]
    for u in data["universities"]:
        pages.append(page_university(data, u))
        for lv in u["levels"]:
            pages.append(page_level(data, site, u, lv))
    for key, label in CATEGORIES:
        pages.append(page_degree(data, key, label))
    pages.append(tpl("videos.html", **common, video_buttons="".join(
        f'<a href="{attr(v["url"])}">{esc(v["title"])}</a>' for v in site["videos"]),
        latest_section=latest_section(site, thumbs, tall),
        video_articles=video_articles(site)))
    pages.append((TPL / "basics.html").read_text(encoding="utf-8"))
    pages.append(page_guides(G))
    for g in G["guides"]:
        pages.append(page_guide(G, g, site, thumbs, A.picture))
    pages.append(tpl("about.html", **common, portrait=portrait))
    pages.append(tpl("contact.html", **common, contact_photo=contact_photo, socials_big=socials(site, "big")))

    # icons, sharing image and server files: fixed names at the site root (see tools/make_icons.py)
    for f in (SRC / "assets/meta").iterdir():
        shutil.copy(f, DIST / f.name)
    for f in (SRC / "root").iterdir():
        shutil.copy(f, DIST / f.name)
    (DIST / "site.webmanifest").write_text(json.dumps({
        "name": site["site_name"], "short_name": "Study In Korea", "start_url": "/", "display": "browser",
        "background_color": "#FFFFFF", "theme_color": "#0C324A",
        "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}, indent=2), encoding="utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8")
    icon_links = ('<link rel="icon" href="/favicon.ico" sizes="32x32">\n'
                  '<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
                  '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
                  '<link rel="manifest" href="/site.webmanifest">')
    (DIST / "404.html").write_text(tpl("404.html", icon_links=icon_links, css_url=css_url), encoding="utf-8")

    head_links = f'<link rel="stylesheet" href="{css_url}">'
    ga = site.get("ga_id", "")
    if ga:  # Google Analytics 4: visits and the clicks site.js reports (owner, 2026-12-03)
        assert re.fullmatch(r"G-[A-Z0-9]{4,20}", ga), f"data/site.json ga_id looks wrong: {ga}"
        head_links += (f'\n<script async src="https://www.googletagmanager.com/gtag/js?id={ga}"></script>\n'
                       "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}"
                       "gtag('js',new Date());var gaPage=location.origin+'/'+(location.pathname.replace(/^\\/|\\/$/g,'')||'home');gtag('set',{page_location:gaPage});"
                       f"gtag('config','{ga}',{{page_location:gaPage}});</script>")
    qidx = f'<script type="application/json" id="qidx">{search_index(data, site, G)}</script>'
    layout = tpl("layout.html", **common,
                 site_url=SITE_URL, icon_links=icon_links,
                 head_links=head_links,
                 pages="@@PAGES@@",
                 mascot_pop=mascot("p", 'class="pmasc"', 'aria-hidden="true"',
                                   neck=(TPL / "partials/mascot-bowtie.svg").read_text(encoding="utf-8")),
                 socials_footer=socials(site, "lite"),
                 ga_note=(" This website counts visits and clicks with Google Analytics." if ga else ""),
                 designer=(f'<a href="{attr(site["designer_url"])}">Muhammad Aqib Khan</a>'
                           if site.get("designer_url") else "Muhammad Aqib Khan"),
                 source=esc(data["source"]),
                 script=js)
    write_checklists(G, site)
    write_pages(layout, pages, qidx, data, site, G)
    print(f"Built dist/: {len(pages)} pages, each at its own address, {n_courses} courses, "
          f"{len(data['universities'])} universities.")


# ---------------------------------------------------------------- visa checklist PDFs (owner, 2026-12-23)
# One printable checklist per degree, made at every build from the "Documents by degree" table of the
# visa-documents guide, so the PDFs never drift from the page. Plain standard-library PDF (Helvetica).
_HW = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278]+[556]*10+[278,278,584,584,584,556,1015,
       667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,
       278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,
       556,500,722,500,500,500,334,260,334,584]
_HB = [278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278]+[556]*10+[333,333,584,584,584,611,975,
       722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,
       333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,
       611,556,778,556,556,500,389,280,389,584]


def _tw(text, bold, size):
    w = _HB if bold else _HW
    return sum(w[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in text) * size / 1000


def _runs(h):
    """HTML fragment -> [(text, bold)], keeping <b> as bold and dropping other tags."""
    out = []
    for part in re.split(r"(</?b(?:\s[^>]*)?>)", h):
        if re.fullmatch(r"<b(?:\s[^>]*)?>", part):
            out.append(None)
        elif part == "</b>":
            out.append(False)
        else:
            out.append(html.unescape(re.sub(r"<[^>]+>", "", part)))
    runs, bold = [], False
    for x in out:
        if x is None:
            bold = True
        elif x is False:
            bold = False
        elif x:
            runs.append((re.sub(r"\s+", " ", x), bold))
    return runs


def _wrap(runs, size, width):
    flat, prev_end_space = [], True
    for text, bold in runs:
        toks = re.findall(r"\S+|\s+", text)
        for t in toks:
            if t.isspace():
                prev_end_space = True
            else:
                flat.append((t, bold, prev_end_space and bool(flat)))
                prev_end_space = False
    lines, line, x = [], [], 0.0
    for t, bold, sp in flat:
        gap = _tw(" ", bold, size) if (sp and line) else 0
        w = _tw(t, bold, size)
        if line and x + gap + w > width:
            lines.append(line); line, x, gap = [], 0.0, 0
        line.append((("" if not line or not sp else " ") + t, bold)); x += gap + w
    if line:
        lines.append(line)
    return lines


def _pdf_str(t):
    b = t.encode("cp1252", "replace")
    return "(" + b.decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


class _Page:
    def __init__(self):
        self.ops, self.links = [], []

    def text(self, x, y, line, size, rgb=(0.059, 0.118, 0.169), bold_rgb=None, spacing=0):
        self.ops.append("BT %.2f Tc %.2f %.2f Td" % (spacing, x, y))
        for t, bold in line:
            self.ops.append("%.3f %.3f %.3f rg" % (bold_rgb if (bold and bold_rgb) else rgb))
            self.ops.append("/%s %.1f Tf %s Tj" % ("F2" if bold else "F1", size, _pdf_str(t)))
        self.ops.append("ET")

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.8):
        if fill:
            self.ops.append("%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*fill, x, y, w, h))
        if stroke:
            self.ops.append("%.3f %.3f %.3f RG %.2f w %.2f %.2f %.2f %.2f re S" % (*stroke, lw, x, y, w, h))

    def rrect(self, x, y, w, h, r, fill=None, stroke=None, lw=0.8):
        k = 0.5523 * r
        path = ("%.2f %.2f m %.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c "
                "%.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c h") % (
            x + r, y, x + w - r, y, x + w - r + k, y, x + w, y + r - k, x + w, y + r, x + w, y + h - r,
            x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h, x + r, y + h,
            x + r - k, y + h, x, y + h - r + k, x, y + h - r, x, y + r, x, y + r - k, x + r - k, y, x + r, y)
        if fill:
            self.ops.append("%.3f %.3f %.3f rg %s f" % (*fill, path))
        if stroke:
            self.ops.append("%.3f %.3f %.3f RG %.2f w %s S" % (*stroke, lw, path))

    def circle(self, cx, cy, r, fill):
        self.rrect(cx - r, cy - r, 2 * r, 2 * r, r, fill=fill)

    def line(self, x1, y1, x2, y2, rgb, lw=0.6):
        self.ops.append("%.3f %.3f %.3f RG %.2f w %.2f %.2f m %.2f %.2f l S" % (*rgb, lw, x1, y1, x2, y2))


def _pdf_bytes(pages):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            "<< /Title (Visa documents checklist) /Author (Study In Korea with Muhammad Aqib Khan) >>"]
    kids = []
    for pg in pages:
        stream = "\n".join(pg.ops).encode("latin-1")
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        cid = len(objs)
        annots = []
        for (x1, y1, x2, y2, url) in pg.links:
            objs.append("<< /Type /Annot /Subtype /Link /Rect [%.1f %.1f %.1f %.1f] /Border [0 0 0] "
                        "/A << /S /URI /URI %s >> >>" % (x1, y1, x2, y2, _pdf_str(url)))
            annots.append("%d 0 R" % len(objs))
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Contents %d 0 R "
                    "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Annots [%s] >>" % (cid, " ".join(annots)))
        kids.append("%d 0 R" % len(objs))
    objs[1] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(kids), len(kids))
    out, offs = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + (o if isinstance(o, bytes) else o.encode("latin-1")) + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


CHECKLISTS = [("bachelors", "Bachelor's", 1), ("masters", "Master's", 2), ("phd", "PhD", 3)]


def write_checklists(G, site):
    g = next((x for x in G["guides"] if x["slug"] == "visa-documents"), None)
    if not g:
        return
    sec = next(s for s in g["sections"] if "<table" in s["html"])["html"]
    rows = re.findall(r"<tr>(.*?)</tr>", sec.split("<tbody>", 1)[1].split("</tbody>", 1)[0], re.S)
    rows = [re.findall(r"<td>(.*?)</td>", r, re.S) for r in rows]
    warn = re.search(r'<div class="gwarn">(.*?)</div>', sec, re.S)
    notes = [n for n in re.findall(r'<p class="gfoot">(.*?)</p>', sec, re.S) if "<a " not in n]
    # PDF look chosen by the owner (2026-12-23): white page, red label and red-edged warning, plain checkboxes
    navy, red, muted, line_c = (0.047, 0.196, 0.290), (0.757, 0.090, 0.125), (0.345, 0.400, 0.459), (0.867, 0.890, 0.914)
    L, R, W = 50, 545.28, 495.28
    guide_url = SITE_URL + "visa-documents/"
    yt = site["socials"]["youtube"]["url"]
    (DIST / "downloads").mkdir(exist_ok=True)
    for key, label, col in CHECKLISTS:
        pages = [_Page()]
        pg, y = pages[0], 790

        def need(h):
            nonlocal pg, y
            if y - h < 110:
                pages.append(_Page()); pg = pages[-1]; y = 790

        pg.text(L, y, [("STUDY IN KOREA WITH MUHAMMAD AQIB KHAN", True)], 8.5, red); y -= 30
        pg.text(L, y, [("D-2 student visa checklist: " + label, True)], 21, navy); y -= 20
        pg.text(L, y, [("Documents to bring to the Korean Embassy in Islamabad. Tick each one when it is ready.", False)], 10.5, muted); y -= 26
        pg.text(L, y, [("Name: ", True), ("_" * 46, False), ("     Date: ", True), ("_" * 18, False)], 10.5, muted); y -= 24
        if warn:
            runs = _runs(warn.group(1))
            if runs and runs[0][1] and not runs[0][0].rstrip().endswith("."):
                runs[0] = (runs[0][0].rstrip() + ".", True)
            wl = _wrap(runs, 10.5, W - 28)
            h = len(wl) * 14.5 + 18
            pg.rect(L, y - h, W, h, fill=(1, 0.957, 0.957)); pg.rect(L, y - h, 4, h, fill=red)
            yy = y - 20
            for ln in wl:
                pg.text(L + 16, yy, ln, 10.5, bold_rgb=red); yy -= 14.5
            y -= h + 22
        pg.line(L, y + 8, R, y + 8, line_c, 0.8)
        n = 0
        for cells in rows:
            if len(cells) < 4 or "&#10003;" not in cells[col] and "\u2713" not in cells[col]:
                continue
            n += 1
            txt = cells[0].replace(" (see below)", "")
            wl = _wrap(_runs(txt), 11, W - 30)
            h = len(wl) * 15 + 12
            need(h)
            pg.rect(L, y - 11, 12, 12, stroke=navy, lw=1)
            yy = y - 9
            for ln in wl:
                pg.text(L + 26, yy, ln, 11); yy -= 15
            y -= h
            pg.line(L + 26, y + 6, R, y + 6, line_c)
        assert n >= 10, f"visa checklist {key}: only {n} documents found"
        y -= 10
        for nt in notes:
            wl = _wrap(_runs(nt), 9, W)
            need(len(wl) * 12 + 6)
            for ln in wl:
                pg.text(L, y, ln, 9, muted); y -= 12
            y -= 6
        fy = 78
        pg.line(L, fy + 26, R, fy + 26, line_c, 0.8)
        pg.text(L, fy + 10, [("Full guide and updates: ", True), (guide_url.replace("https://", ""), False)], 9.5, navy)
        pg.links.append((L, fy + 6, L + 330, fy + 20, guide_url))
        pg.text(L, fy - 5, [("Videos on studying in Korea: ", True), (yt.replace("https://", ""), False)], 9.5, navy)
        pg.links.append((L, fy - 9, L + 330, fy + 5, yt))
        pg.text(L, fy - 22, [(f"Embassy information checked on {nice_date(g.get('checked', ''))}. "
                              "Rules can change: confirm with the embassy before you apply.", False)], 8.5, muted)
        (DIST / "downloads" / f"visa-checklist-{key}.pdf").write_bytes(_pdf_bytes(pages))


# ---------------------------------------------------------------- one file per page (owner, 2026-12-22)
# Every page has its own address (/uni-sejong-masters/), title, description and canonical link, so Google can
# list each one. Old addresses (/#uni-sejong-masters) still work: the Home file sends them to the new one.
SITE_TITLE = "Study In Korea with Muhammad Aqib Khan"


def plain_text(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


# Search titles end with this short name (the long site name was cut off by Google; 2026-12-22).
TITLE_END = " | Aqib in Korea"


def short_uni(name):
    """'Ulsan National Institute of Science and Technology (UNIST)' -> 'UNIST'; other names lose the bracket."""
    m = re.fullmatch(r"(.*?)\s*\((.*)\)", name)
    if not m:
        return name
    return m.group(1) if len(m.group(1)) <= 32 else m.group(2)


def tuition_from(levels):
    """'Tuition from 3,857,000 KRW per semester', or nothing when any fee is yearly, missing or not in KRW."""
    lows = []
    for lv in levels:
        for p in lv["programs"]:
            fee = p.get("tuition_combined") or p.get("tuition_krw") or ""
            nums = [int(x.replace(",", "")) for x in re.findall(r"([\d,]{7,})\s*KRW", fee)]
            if not nums or "annual" in fee.lower() or "year" in fee.lower():
                return ""
            lows.append(min(nums))
    return f"Tuition from {min(lows):,} KRW per semester" if lows else ""


def page_meta(name, sec, default_desc):
    """For a new page with no entry in data/seo.json yet: title and description from its own heading and subtitle."""
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", sec, re.S)
    sub = re.search(r'<p class="sub">(.*?)</p>', sec, re.S)
    print(f"Note: /{name}/ has no entry in data/seo.json, so its search title comes from its heading.")
    return (plain_text(h1.group(1)) if h1 else name.replace("-", " ").title(),
            textwrap.shorten(plain_text(sub.group(1)) if sub else html.unescape(default_desc), 160, placeholder="..."))


def has_fees(levels):
    return any(p.get("tuition_combined") or p.get("tuition_krw") or p.get("tuition_usd") for lv in levels for p in lv["programs"])


def fit(first, *more, limit=160):
    """The first sentence plus as many of the others, in order, as fit."""
    for m in more:
        if m and len(first) + 1 + len(m) <= limit:
            first += " " + m
    return first


def shown_facts(facts):
    """'Requirements, scholarships and dormitory.' naming only the facts the page really has (not N/A or TBC)."""
    def real(key):
        vals = [(e.get("value") or e.get("krw") or e.get("usd") or "").strip() for e in facts.get(key) or []]
        return any(v and not re.fullmatch(r"(?i)(n/?a|-|—|details tbc|tbc)\.?", v) for v in vals)
    parts = [w for k, w in (("requirements", "requirements"), ("scholarship", "scholarships"), ("dormitory", "dormitory")) if real(k)]
    if not parts:
        return ""
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:] + "."


def seo_pages(data):
    """{page name: (title, description)} for every page: data/seo.json, plus universities and degrees from the data."""
    texts = json.loads((ROOT / "data/seo.json").read_text(encoding="utf-8"))
    counts = {"n_unis": len(data["universities"]), "n_courses": sum(1 for _ in all_programs(data)), "intake": intakes_text(intakes(data))}
    out = {k: (v["title"], v["desc"].format(**counts)) for k, v in texts.items() if k != "_about"}
    for key, label in CATEGORIES:
        n = sum(any(key in lv["categories"] for lv in u["levels"]) for u in data["universities"])
        out[key] = (f"{label} in South Korea: Universities & Courses",
                    f"{label} programs in South Korea for international students at {n} universities. "
                    f"Compare course counts and deadlines, then open one for fees.")
    for u in data["universities"]:
        name, place = short_uni(u["name"]), u["city"]
        degrees = ", ".join(short_level(lv) for lv in u["levels"])
        n = sum(len(lv["programs"]) for lv in u["levels"])
        # The university overview shows degrees, course counts and deadlines only (SEO review 2026-12-22).
        out[f"uni-{u['slug']}"] = (
            f"{name}: Courses & Admission",
            fit(f"{name} in {place}, South Korea: {plural(n, 'course')} for international students ({degrees}).",
                "See deadlines, then open a degree for fees and requirements."))
        for lv in u["levels"]:
            level, fee = short_level(lv), tuition_from([lv])
            title = f"{name} {level}: " + ("Fees & Requirements" if has_fees([lv]) else "Courses & Requirements")
            if len(title) > 60:  # e.g. "Integrated Masters & PhD / PhD": keep the degree, drop the tail
                title = f"{name} {level}"
            out[f"uni-{u['slug']}-{lv['slug']}"] = (
                title,
                fit(f"{level} at {name}, {place}: {plural(len(lv['programs']), 'course')} for international students.",
                    fee and fee + ".", shown_facts(lv["facts"])))
    return out


# ---------------------------------------------------------------- structured data for search engines (2026-12-22)
def json_ld(name, sec, title, desc, full, site, G):
    """Who runs the site, where the page sits, and for guides who wrote them. Only facts shown on the site."""
    me = SITE_URL + "#aqib"
    person = {"@type": "Person", "@id": me, "name": site["owner"], "url": SITE_URL + "about/",
              "sameAs": [site["socials"][k]["url"] for k in ("youtube", "instagram", "tiktok")]
              + ([site["designer_url"]] if site.get("designer_url") else [])}
    graph = []
    if name == "home":
        graph += [{"@type": "WebSite", "@id": SITE_URL + "#website", "url": SITE_URL, "name": "Aqib in Korea",
                   "alternateName": [site["site_name"], "aqibinkorea.com"], "inLanguage": "en",
                   "publisher": {"@id": me}}, person]
    elif name == "about":
        graph.append({"@type": "ProfilePage", "url": full, "mainEntity": person})
    guide = next((g for g in G["guides"] if g["slug"] == name), None)
    if guide:
        graph.append({"@type": "Article", "headline": title, "description": desc, "url": full, "inLanguage": "en",
                      "dateModified": guide.get("checked", G["checked"]), "author": person, "publisher": {"@id": me}})
    if name != "home":
        trail = [("Home", SITE_URL)]
        crumb = re.search(r'<nav class="crumb"[^>]*>(.*?)</nav>', sec, re.S)
        for slug, text in re.findall(r'<a href="#([a-z0-9-]+)">(.*?)</a>', crumb.group(1)) if crumb else []:
            trail.append((plain_text(text), f"{SITE_URL}{slug}/"))
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", sec, re.S)
        last = re.search(r"<span>(.*?)</span>", crumb.group(1)) if crumb and not guide else None
        trail.append((plain_text((last or h1).group(1)), full))
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": t, "item": u} for i, (t, u) in enumerate(trail, 1)]})
    text = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":"))
    return '<script type="application/ld+json">' + text.replace("<", "\\u003c") + "</script>"


def write_pages(layout, pages, qidx, data, site, G):
    names = [re.search(r'id="p-([a-z0-9-]+)"', s).group(1) for s in pages]
    known = set(names)

    def url(n):
        return "/" if n == "home" else f"/{n}/"

    def fix(h):
        h = re.sub(r'href="#([a-z0-9-]+)"', lambda m: f'href="{url(m.group(1))}"' if m.group(1) in known else m.group(0), h)
        h = re.sub(r'((?:src|href)=")((?:assets|css)/)', r"\1/\2", h)
        h = re.sub(r'srcset="([^"]*)"', lambda m: 'srcset="' + re.sub(r'(^|,\s*)assets/', r'\1/assets/', m.group(1)) + '"', h)
        return h

    default_desc = re.search(r'<meta name="description" content="([^"]*)">', layout).group(1)
    shell = fix(layout)
    # outside links open in a new tab (written into the HTML, so it works without the script)
    newtab = lambda h: re.sub(r'<a ((?:class="[^"]*" )?href="https?://[^"]+")', r'<a \1 target="_blank" rel="noopener"', h)
    redirect = ('<script>(function(){var n=' + json.dumps(sorted(known - {"home"}), separators=(",", ":"))
                + ';function go(){var h=location.hash.slice(1);if(n.indexOf(h)>=0)location.replace("/"+h+"/"+location.search);}'
                + 'go();addEventListener("hashchange",go);})();</script>')
    urls = []
    seo = seo_pages(data)
    for name, sec in zip(names, pages):
        title, desc = seo[name] = seo.get(name) or page_meta(name, sec, default_desc)
        if len(title + TITLE_END) <= 62:  # longer ones would be cut off in search results
            title += TITLE_END
        full = SITE_URL.rstrip("/") + url(name)
        sec = re.sub(r'class="page(?: on)?"', 'class="page on"', sec, count=1)
        if re.search(r"</h1>(?:(?!<h2[ >]).)*?<h3[ >]", sec, re.S):  # no jump from h1 to h3; site.css gives both the same look
            sec = re.sub(r"<(/?)h3(?=[ >])", r"<\1h2", sec)
            sec = re.sub(r"<(/?)h4(?=[ >])", r"<\1h3", sec)
        body = fix(sec) + ("\n" + qidx if 'class="fsearch"' in sec else "")
        h = shell.replace("@@PAGES@@", body)
        h = h.replace(f"<title>{SITE_TITLE}</title>", f"<title>{esc(title)}</title>")
        h = h.replace(f'<meta name="description" content="{default_desc}">', f'<meta name="description" content="{attr(desc)}">')
        h = h.replace(f'<link rel="canonical" href="{SITE_URL}">', f'<link rel="canonical" href="{full}">')
        h = h.replace(f'<meta property="og:url" content="{SITE_URL}">', f'<meta property="og:url" content="{full}">')
        h = h.replace(f'<meta property="og:title" content="{SITE_TITLE}">', f'<meta property="og:title" content="{esc(title)}">')
        h = h.replace(f'<meta name="twitter:title" content="{SITE_TITLE}">', f'<meta name="twitter:title" content="{esc(title)}">')
        for tag in ('property="og:description"', 'name="twitter:description"'):
            h = re.sub(f'<meta {tag} content="[^"]*">', lambda m: f'<meta {tag} content="{attr(desc)}">', h)
        h = h.replace("</head>", json_ld(name, sec, seo[name][0], desc, full, site, G) + "\n</head>", 1)
        if name == "home":
            h = h.replace("<head>\n", "<head>\n" + redirect + "\n", 1)
        out = DIST / "index.html" if name == "home" else DIST / name / "index.html"
        out.parent.mkdir(exist_ok=True)
        out.write_text(newtab(h), encoding="utf-8")
        urls.append(full)
    today = datetime.date.today().isoformat()
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc><lastmod>{today}</lastmod></url>\n" for u in urls) + "</urlset>\n",
        encoding="utf-8")


if __name__ == "__main__":
    build()
