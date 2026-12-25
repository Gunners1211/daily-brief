"""Builds The Daily Brief from public news feeds. Standard library only."""
import html, json, pathlib, re, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

BBC = "https://feeds.bbci.co.uk/"
GU = "https://www.theguardian.com/"
SKY = "https://feeds.skynews.com/feeds/rss/"
# Google News top headlines: used only to judge importance, never displayed
GOOGLE = [
    "https://news.google.com/rss?hl=en-GB&gl=GB&ceid=GB:en",
    "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-GB&gl=GB&ceid=GB:en",
    "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-GB&gl=GB&ceid=GB:en",
]
# Financial Times headlines: used only to judge importance, never displayed
FT = ["https://www.ft.com/rss/home/uk"]  # home section only
CITYAM = "https://www.cityam.com/feed/"
CNBC = "https://www.cnbc.com/id/10000664/device/rss/rss.html"
TOP_STORIES = 5
# section name, number of stories, feeds
SECTIONS = [
    ("UK news", 5, [BBC + "news/uk/rss.xml", GU + "uk-news/rss", SKY + "uk.xml"]),
    ("Politics", 5, [BBC + "news/politics/rss.xml", GU + "politics/rss", SKY + "politics.xml"]),
    ("World affairs", 5, [BBC + "news/world/rss.xml", GU + "world/rss", SKY + "world.xml"]),
    ("Business and economy", 5, [BBC + "news/business/rss.xml", GU + "uk/business/rss", SKY + "business.xml", CITYAM]),
    ("Money and markets", 5, [GU + "uk/money/rss", GU + "business/stock-markets/rss", CNBC]),
    ("Sport", 5, [BBC + "sport/football/teams/arsenal/rss.xml", BBC + "sport/rss.xml", GU + "uk/sport/rss"]),
]
# words that push a story up its section
FAVOURITES = {"Sport": ["arsenal"], "Money and markets": ["interest rate", "inflation", "mortgage", "energy bill", "tax"]}
# headlines containing any of these are dropped
BLOCKED = []
STOPWORDS = set("that this with from have will after over says said what when your about into more than been their they were amid could would news live year years first last people".split())


def clean(text):
    text = re.sub(r"<a\b[^>]*>\s*Continue reading.*?</a>", "", text or "", flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = " ".join(html.unescape(text).split())
    return text if len(text) <= 320 else text[:320].rsplit(" ", 1)[0] + "…"


def read_feed(url):
    request = urllib.request.Request(url, headers={"User-Agent": "DailyBrief/1.0 (personal reader)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        root = ET.fromstring(response.read())
    cutoff = datetime.now(timezone.utc) - timedelta(hours=36)
    items = []
    for item in root.iter("item"):
        try:
            published = parsedate_to_datetime(item.findtext("pubDate"))
        except (TypeError, ValueError):
            continue
        link = (item.findtext("link") or "").strip()
        title = clean(item.findtext("title"))
        if published >= cutoff and title and link.startswith("https://"):
            names = {"bbci": "BBC", "skynews": "Sky News", "cityam": "City AM", "cnbc": "CNBC"}
            source = next((n for key, n in names.items() if key in url), "The Guardian")
            items.append({"headline": title, "summary": clean(item.findtext("description")), "url": link, "source": source})
    return items


def words(headline):
    return {w for w in re.findall(r"[a-z0-9]+", headline.lower()) if len(w) > 3 and w not in STOPWORDS}


def same_story(a, b):
    shared = a & b
    return len(shared) >= 3 or (len(shared) >= 2 and len(shared) / len(a | b) >= 0.3)


def safe_read(url):
    try:
        items = read_feed(url)
        print(f"{len(items)} stories from {url}")
        return items
    except Exception as error:
        print(f"Skipped {url}: {error}")
        return []


def collect():
    pool = []
    for section, _, urls in SECTIONS:
        for url in urls:
            for position, story in enumerate(safe_read(url)[:30]):
                pool.append({**story, "section": section, "position": position, "words": words(story["headline"])})
    # Google News headlines end with " - Publisher"
    google = [words(item["headline"].rsplit(" - ", 1)[0]) for url in GOOGLE for item in safe_read(url)[:30]]

    ft = [words(item["headline"]) for url in FT for item in safe_read(url)]
    print(f"FT headlines read: {len(ft)}")

    for story in pool:
        story["ft"] = any(len(story["words"] & f) >= 2 for f in ft)
        covered = {other["source"] for other in pool if same_story(story["words"], other["words"])}
        score = 3 * len(covered - {story["source"]})
        score += 4 if any(same_story(story["words"], g) for g in google) else 0
        score += max(0, 10 - story["position"]) / 3
        score += 6 if story["ft"] else 0
        text = story["headline"].lower()
        score += 5 if any(re.search(rf"\b{re.escape(k)}", text) for k in FAVOURITES.get(story["section"], [])) else 0
        story["score"] = score

    ranked = sorted(pool, key=lambda s: s["score"], reverse=True)
    chosen = []

    def take(candidates, wanted, label=None):
        count = 0
        for story in candidates:
            if count == wanted:
                break
            if any(word in story["headline"].lower() for word in BLOCKED):
                continue
            if any(story["url"] == c["url"] or same_story(story["words"], c["words"]) for c in chosen):
                continue
            chosen.append({**story, "section": label or story["section"]})
            count += 1

    # sport and money tips are kept out of the front-page top stories
    take([s for s in ranked if s["section"] not in ("Sport", "Money and markets")], TOP_STORIES, "Top stories")
    for section, wanted, _ in SECTIONS:
        candidates = [s for s in ranked if s["section"] == section]
        if section == "Business and economy":
            # always show up to two City AM stories, then fill the rest by rank
            before = len(chosen)
            take([s for s in candidates if s["source"] == "City AM"], 2, section)
            wanted -= len(chosen) - before
        take(candidates, wanted)
    keys = ("section", "headline", "summary", "url", "source", "ft")
    return [{k: story[k] for k in keys} for story in chosen]


PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Daily Brief</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;600&family=Newsreader:opsz,wght@6..72,400;6..72,600;6..72,700&display=swap">
<style>
body{margin:0;background:#fff;color:#121417;font:18px/1.55 Newsreader,Georgia,serif}
main,header{max-width:720px;margin:auto;padding:0 16px}
header{text-align:center}
h1{font-size:clamp(32px,9.8vw,70px);text-transform:uppercase;white-space:nowrap;margin:14px 0 4px;line-height:1}
h2{font-size:26px;border-top:2px solid #121417;padding-top:8px;margin:30px 0 0}
h3{font-size:25px;line-height:1.15;margin:0 0 6px}
article{overflow-wrap:anywhere;padding:14px 0;border-bottom:1px solid #d9dce0}
article.lead{border-bottom:3px double #121417;padding:18px 0 20px}
article.lead h3{font-size:clamp(33px,9vw,48px);line-height:1.08;font-weight:700;letter-spacing:-.01em}
article.lead p{font-size:21px;line-height:1.45;margin:10px 0}
.kicker{font:600 13px "Libre Franklin",sans-serif;color:#8c1d2f;margin-bottom:8px}
article.lead p.kicker{font-size:13px;margin:0 0 8px}
svg{display:block;width:100%;height:auto;margin-bottom:14px}
.jump{display:flex;gap:20px;overflow-x:auto;white-space:nowrap;border-bottom:1px solid #d9dce0;padding:6px 0}
.jump button{background:none;border:0;padding:5px 0;font:14px "Libre Franklin",sans-serif;color:#555b63}
section{scroll-margin-top:10px}
p{margin:0 0 6px}
a{color:#173a5e}
.meta,nav,input,a.src{font:14px "Libre Franklin",sans-serif;color:#555b63}
a.src{color:#173a5e}
nav{display:flex;justify-content:center;gap:32px;border-top:3px solid #121417;border-bottom:1px solid #121417;margin-top:10px;padding:10px}
nav a{color:#121417;font-weight:600;text-decoration:none}
input{box-sizing:border-box;width:100%;padding:11px;border:1px solid #9aa0a8;font-size:16px;margin-top:16px}
</style></head><body>
<header><h1>The Daily Brief</h1><div class="meta" id="date"></div><nav><a href="#">Latest</a><a href="#archive">Archive</a></nav></header>
<main id="main">Loading…</main>
<script>
const main = document.getElementById('main');
let editions = [];
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
const day = d => new Date(d + 'T12:00:00Z');
const long = d => day(d).toLocaleDateString('en-GB', {weekday:'long', day:'numeric', month:'long', year:'numeric', timeZone:'UTC'});
const week = d => { const x = day(d); x.setUTCDate(x.getUTCDate() - (x.getUTCDay() + 6) % 7); return x.toISOString().slice(0, 10); };

function story(s, lead) {
  const a = el('article', '', lead ? 'lead' : '');
  const link = el('a', 'Read at ' + s.source, 'src');
  link.href = s.url;
  a.append(el('h3', s.headline), el('p', s.summary), link);
  if (s.ft) a.append(el('span', ' · Topic also in FT headlines', 'meta'));
  return a;
}
// A drawn river skyline, used instead of news photographs
function art() {
  const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 640 300');
  svg.setAttribute('aria-hidden', 'true');
  const add = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); svg.append(e); };
  add('rect', {width: 640, height: 300, fill: '#dfe6ec'});
  add('circle', {cx: 490, cy: 76, r: 36, fill: '#8c1d2f'});
  [110, 70, 140, 90, 170, 80, 120, 60, 150, 100].forEach((h, i) =>
    add('rect', {x: i * 64, y: 230 - h, width: 58, height: h, fill: i % 2 ? '#173a5e' : '#3d5f80'}));
  add('rect', {y: 230, width: 640, height: 70, fill: '#121417'});
  add('path', {d: 'M0 252 Q160 232 320 255 T640 248 V278 Q480 296 320 276 T0 280 Z', fill: '#7895ae'});
  return svg;
}
function show(e) {
  document.getElementById('date').textContent = long(e.date) + ', updated ' + e.time;
  const [first, ...rest] = e.stories;
  const jump = el('div', '', 'jump');
  const lead = story(first, true);
  lead.prepend(art(), el('p', first.section, 'kicker'));
  main.replaceChildren(jump, lead);
  const sections = {};
  rest.forEach(s => {
    if (!sections[s.section]) {
      const box = sections[s.section] = el('section');
      box.append(el('h2', s.section));
      const button = el('button', s.section);
      button.onclick = () => box.scrollIntoView({behavior: 'smooth'});
      jump.append(button);
      main.append(box);
    }
    sections[s.section].append(story(s));
  });
  main.append(el('p', 'Headlines and summaries from BBC, Guardian, Sky News, City AM and CNBC feeds, ranked automatically.', 'meta'));
  const ftLink = el('a', 'Open the Financial Times', 'src');
  ftLink.href = 'https://www.ft.com/';
  main.append(ftLink);
}
function archive() {
  document.getElementById('date').textContent = 'Archive';
  const box = el('input'), list = el('div');
  box.type = 'search'; box.placeholder = 'Search headlines, summaries or dates';
  const draw = () => {
    list.replaceChildren();
    const q = box.value.toLowerCase(); let w = '';
    for (const e of editions) {
      const hits = e.stories.filter(s => (e.date + ' ' + long(e.date) + ' ' + s.headline + ' ' + s.summary).toLowerCase().includes(q));
      if (!hits.length) continue;
      if (week(e.date) !== w) list.append(el('h2', 'Week of ' + long(w = week(e.date))));
      const a = el('article'), link = el('a', long(e.date)); link.href = '#' + e.date;
      a.append(link, el('p', q ? hits.slice(0, 3).map(s => s.headline).join('; ') : hits[0].headline));
      list.append(a);
    }
    if (!list.children.length) list.append(el('p', 'No editions match.'));
  };
  box.oninput = draw; draw(); main.replaceChildren(box, list);
}
function route() {
  const h = location.hash.slice(1);
  if (h === 'archive') archive();
  else show(editions.find(e => e.date === h) || editions[0]);
  scrollTo(0, 0);
}
fetch('editions.json', {cache: 'no-store'}).then(r => r.json()).then(data => { editions = data; onhashchange = route; route(); })
  .catch(() => main.textContent = 'Could not load the editions. Please refresh.');
</script></body></html>
"""


def main():
    now = datetime.now(ZoneInfo("Europe/London"))
    data, site = pathlib.Path("data"), pathlib.Path("site")
    data.mkdir(exist_ok=True)
    site.mkdir(exist_ok=True)
    today = data / f"{now:%Y-%m-%d}.json"
    # The first successful build of the day is kept; later runs only republish it.
    if not today.exists():
        stories = collect()
        if not stories:
            raise SystemExit("No stories found, so nothing was published.")
        edition = {"date": f"{now:%Y-%m-%d}", "time": f"{now:%H:%M}", "stories": stories}
        today.write_text(json.dumps(edition, ensure_ascii=False, indent=1), encoding="utf-8")
    editions = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(data.glob("*.json"), reverse=True)]
    (site / "editions.json").write_text(json.dumps(editions, ensure_ascii=False), encoding="utf-8")
    (site / "index.html").write_text(PAGE, encoding="utf-8")


if __name__ == "__main__":
    main()
