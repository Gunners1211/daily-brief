"""Builds The Daily Brief from public news feeds. Standard library only."""
import html, json, pathlib, re, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

BBC = "https://feeds.bbci.co.uk/"
GU = "https://www.theguardian.com/"
# section name, number of stories, feeds
SECTIONS = [
    ("UK news", 2, [BBC + "news/uk/rss.xml", GU + "uk-news/rss"]),
    ("World affairs", 2, [BBC + "news/world/rss.xml", GU + "world/rss"]),
    ("Business and economy", 1, [BBC + "news/business/rss.xml", GU + "uk/business/rss"]),
    ("Technology and science", 2, [BBC + "news/technology/rss.xml", GU + "science/rss"]),
    ("Sport", 1, [BBC + "sport/rss.xml", GU + "uk/sport/rss"]),
]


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
            items.append({
                "headline": title,
                "summary": clean(item.findtext("description")),
                "url": link,
                "source": "BBC" if "bbc" in url else "The Guardian",
            })
    return items


def collect():
    stories, seen = [], set()
    for name, wanted, urls in SECTIONS:
        feeds = []
        for url in urls:
            try:
                feeds.append(read_feed(url))
            except Exception as error:
                print(f"Skipped {url}: {error}")
        # alternate between publishers, keeping each feed's own order
        mixed = [feed[i] for i in range(30) for feed in feeds if i < len(feed)]
        count = 0
        for story in mixed:
            if count == wanted:
                break
            if story["url"] in seen or story["headline"].lower() in seen:
                continue
            seen.update([story["url"], story["headline"].lower()])
            stories.append({"section": name, **story})
            count += 1
    return stories


PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Daily Brief</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;600&family=Newsreader:opsz,wght@6..72,400;6..72,600;6..72,700&display=swap">
<style>
body{margin:0;background:#fff;color:#121417;font:18px/1.55 Newsreader,Georgia,serif}
main,header{max-width:720px;margin:auto;padding:0 16px}
header{text-align:center}
h1{font-size:clamp(34px,10.5vw,70px);text-transform:uppercase;white-space:nowrap;margin:14px 0 4px;line-height:1}
h2{font:600 14px "Libre Franklin",sans-serif;color:#8c1d2f;border-top:2px solid #121417;padding-top:8px;margin:28px 0 0}
h3{font-size:25px;line-height:1.15;margin:0 0 6px}
article{overflow-wrap:anywhere;padding:14px 0;border-bottom:1px solid #d9dce0}
article.lead h3{font-size:36px}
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
  return a;
}
function show(e) {
  document.getElementById('date').textContent = long(e.date) + ', updated ' + e.time;
  main.replaceChildren(el('p', 'Headlines and summaries from publisher feeds, selected automatically.', 'meta'));
  let section = '';
  e.stories.forEach((s, i) => {
    if (s.section !== section) main.append(el('h2', section = s.section));
    main.append(story(s, i === 0));
  });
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
