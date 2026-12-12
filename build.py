#!/usr/bin/env python3
"""Build the static blog "Phim và đời thật — Gin Motivation Review" into docs/.

Stdlib + Pillow only. Usage:  python3 build.py

Articles live in content/<slug>.md (simple front matter + Markdown subset, see
README section at the bottom of this file). Images referenced in an article are
looked up in docs/img/<slug>/; if missing there they are imported once from
MEDIA_ROOT/<media dir>/images/ (resized to max 1200 px wide, JPEG q80), and the
credit taken from that folder's assets.json is stored in content/credits.json.
Only public-domain / CC0 / CC BY licences are accepted.
"""
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

# ---------------------------------------------------------------- settings --
BASE_URL = "https://phimvadoithat.com/"

SITE_NAME = "Phim và đời thật — Gin Motivation Review"
SITE_DESC = ("Bài viết tiếng Việt về những câu chuyện có thật đằng sau các bộ phim: "
             "không gian, thiên tài khoa học, người thường làm điều phi thường.")
YOUTUBE_CHANNEL = "https://www.youtube.com/channel/UCP5FkT8KXHW6ImOF87FyB7g"
TIKTOK = "https://www.tiktok.com/@ginmotivationreview"
FACEBOOK = "https://www.facebook.com/ginmotivationreview"
INSTAGRAM = "https://www.instagram.com/ginmotivationreview"
ORG_NAME = "Gin Motivation Review"
DEFAULT_DATE = "2026-11-29"          # datePublished/dateModified/uploadDate unless front matter says otherwise
DESC_MAX = 160
LOGO_SRC = Path("/Users/firegroup/task_home_lab/business/youtube-automation/channel-profile/avatar.png")
LOGO_MAX, OG_W, OG_H, OG_Q, SITE_BG = 512, 1200, 630, 82, "#fbfaf7"
AFFILIATE_DISCLOSURE = ("(Link tiếp thị liên kết: trang nhận một khoản hoa hồng nhỏ "
                        "nếu bạn mua, giá không đổi.)")

PLAYLISTS = [
    ("kinh-doanh", "Phim kinh doanh và đời thật", ["air", "the-founder", "tetris", "the-social-network", "catch-me-if-you-can"]),
    ("khong-gian", "Không gian có thật",
     ["october-sky", "the-right-stuff", "hidden-figures", "first-man", "apollo-13", "apollo-11"]),
    ("thien-tai", "Thiên tài khoa học có thật",
     ["imitation-game", "ramanujan", "theory-of-everything", "radioactive", "oppenheimer"]),
    ("nguoi-thuong", "Người thường làm điều phi thường",
     ["the-aviator", "race", "hacksaw-ridge", "sully", "gandhi", "unbroken", "lincoln", "hershey", "rush", "escape-from-alcatraz"]),
    ("lich-su", "Lịch sử và đời thật", ["darkest-hour", "titanic", "schindlers-list", "the-kings-speech", "dunkirk", "the-great-escape"]),
    ("am-nhac", "Âm nhạc và đời thật", ["bohemian-rhapsody", "amadeus"]),
    ("chau-a", "Châu Á có thật", ["hachi", "thirteen-lives", "the-last-emperor", "the-impossible"]),
]

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
DOCS = ROOT / "docs"
CREDITS_FILE = CONTENT / "credits.json"
MEDIA_ROOT = Path("/Users/firegroup/task_home_lab/business/youtube-90-day/local-media/original")
MEDIA_DIR_ALIAS = {"october-sky": "october-sky-2"}   # long-video photos live in the Short folder
MAX_W, THUMB_W, JPEG_Q = 1200, 480, 80

ALLOWED_LICENCE = re.compile(r"^(public domain.*|pdm.*|cc0.*|cc by \d(\.\d)?( [a-z]{2})?)$", re.I)


def licence_ok(lic):
    lic = (lic or "").strip()
    return bool(ALLOWED_LICENCE.match(lic)) and not re.search(r"\b(sa|nc|nd)\b", lic, re.I)


# ------------------------------------------------------------------ parsing --
def parse_article(path):
    """Front matter between '---' lines: 'key: value' and 'key:' followed by '- item' lines."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        sys.exit(f"{path}: missing front matter")
    meta, key = {}, None
    for line in m.group(1).splitlines():
        if line.startswith("- ") and key:
            meta.setdefault(key, [])
            if not isinstance(meta[key], list):
                meta[key] = []
            meta[key].append(line[2:].strip())
        elif ":" in line:
            key, val = line.split(":", 1)
            key, val = key.strip(), val.strip()
            meta[key] = val if val else []
    meta["slug"] = path.stem
    blocks = []                      # ("h2", text) / ("p", text) / ("img", file, caption)
    for chunk in re.split(r"\n\s*\n", m.group(2).strip()):
        chunk = chunk.strip()
        im = re.fullmatch(r"!\[(.*?)\]\((.+?)\)", chunk)
        if chunk.startswith("## "):
            blocks.append(("h2", chunk[3:].strip()))
        elif im:
            blocks.append(("img", im.group(2).strip(), im.group(1).strip()))
        elif chunk:
            blocks.append(("p", " ".join(chunk.split())))
    meta["blocks"] = blocks
    return meta


def inline(text):
    """Escape, then **bold** and *italic*."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)
    return t


def strip_inline(text):
    return re.sub(r"\*+", "", text)


def esc(text):
    return html.escape(text, quote=True)


def valid_date(value, where):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        sys.exit(f"{where}: date must be YYYY-MM-DD, got {value!r}")
    return value


def vn_date(iso):
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


def meta_description(text, limit=DESC_MAX):
    """Whole sentences from text up to `limit` chars; a single over-long sentence is cut at a word."""
    s = " ".join(strip_inline(text).split())
    out = ""
    for sent in re.split(r"(?<=[.?!])\s+", s):
        cand = f"{out} {sent}".strip()
        if len(cand) > limit:
            break
        out = cand
    if not out:
        out = s[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return out


def jsonld(data):
    """<script type=application/ld+json>; '</' escaped so the block can never close the script early."""
    txt = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{txt}</script>'


def logo_ld():
    w, h = image_size("logo.png")
    return {"@type": "ImageObject", "@id": BASE_URL + "#logo", "url": BASE_URL + "logo.png",
            "contentUrl": BASE_URL + "logo.png", "width": w, "height": h}


def org_ld():
    return {"@type": "Organization", "@id": BASE_URL + "#org", "name": ORG_NAME, "url": BASE_URL,
            "logo": logo_ld(), "image": {"@id": BASE_URL + "#logo"},
            "sameAs": [YOUTUBE_CHANNEL, FACEBOOK, TIKTOK, INSTAGRAM]}


def stale(out, src):
    return not out.exists() or out.stat().st_mtime < src.stat().st_mtime


def ensure_logo():
    """docs/logo.png from the channel avatar, max LOGO_MAX px square side."""
    out = DOCS / "logo.png"
    if stale(out, LOGO_SRC):
        from PIL import Image
        with Image.open(LOGO_SRC) as im:
            im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
            if max(im.size) > LOGO_MAX:
                im.thumbnail((LOGO_MAX, LOGO_MAX), Image.LANCZOS)
            im.save(out, "PNG", optimize=True)
    return "logo.png"


def cover_crop(im, w, h):
    from PIL import Image
    sw, sh = im.size
    scale = max(w / sw, h / sh)
    im = im.resize((max(w, round(sw * scale)), max(h, round(sh * scale))), Image.LANCZOS)
    # centred horizontally; portrait sources anchor 1/4 from the top so heads are not cut off
    left = (im.width - w) // 2
    top = (im.height - h) // 4 if sh > sw else (im.height - h) // 2
    return im.crop((left, top, left + w, top + h))


def ensure_og(web):
    """1200x630 share image (centred cover crop of the card photo) at img/<slug>/og.jpg."""
    src = DOCS / web
    out = src.with_name("og.jpg")
    if stale(out, src):
        from PIL import Image
        with Image.open(src) as im:
            cover_crop(im.convert("RGB"), OG_W, OG_H).save(out, "JPEG", quality=OG_Q, optimize=True, progressive=True)
    return str(out.relative_to(DOCS))


def ensure_home_og():
    """1200x630 share image for the home page: the logo centred on the site background colour."""
    out, logo = DOCS / "img" / "og-home.jpg", DOCS / "logo.png"
    if stale(out, logo):
        from PIL import Image
        canvas = Image.new("RGB", (OG_W, OG_H), SITE_BG)
        with Image.open(logo) as im:
            im = im.convert("RGBA")
            side = min(OG_H - 130, im.width)
            im = im.resize((side, side), Image.LANCZOS)
            canvas.paste(im, ((OG_W - side) // 2, (OG_H - side) // 2), im)
        canvas.save(out, "JPEG", quality=OG_Q, optimize=True, progressive=True)
    return str(out.relative_to(DOCS))


def image_size(web):
    from PIL import Image
    with Image.open(DOCS / web) as im:
        return im.size


# ------------------------------------------------------------------- images --
def load_credits():
    if CREDITS_FILE.exists():
        return json.loads(CREDITS_FILE.read_text(encoding="utf-8"))
    return {}


def ensure_image(slug, fname, credits):
    """Return (web path relative to docs, credit dict). Imports from MEDIA_ROOT if needed."""
    stem = Path(fname).stem
    out_dir = DOCS / "img" / slug
    out = out_dir / f"{stem}.jpg"
    key = f"{slug}/{fname}"
    if not out.exists() or key not in credits:
        src_dir = MEDIA_ROOT / MEDIA_DIR_ALIAS.get(slug, slug) / "images"
        assets = json.loads((src_dir / "assets.json").read_text(encoding="utf-8"))
        asset = next((a for a in assets if a["file"] == fname), None)
        if asset is None:
            sys.exit(f"{key}: not listed in assets.json, licence unknown")
        credits[key] = {
            "author": asset.get("artist") or "Unknown",
            "license": asset["license"],
            "license_url": asset.get("license_url"),
            "source": asset["page"],
            "title": asset.get("title", "").removeprefix("File:"),
        }
        if not out.exists():
            from PIL import Image
            out_dir.mkdir(parents=True, exist_ok=True)
            with Image.open(src_dir / fname) as im:
                im = im.convert("RGB")
                if im.width > MAX_W:
                    im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
                im.save(out, "JPEG", quality=JPEG_Q, optimize=True, progressive=True)
    if not licence_ok(credits[key]["license"]):
        sys.exit(f"{key}: licence '{credits[key]['license']}' not allowed")
    return f"img/{slug}/{stem}.jpg", credits[key]


def ensure_thumb(web):
    """3:2 card thumbnail next to the article image; returns its path relative to docs."""
    out = DOCS / web
    thumb = out.with_name(out.stem + "-thumb.jpg")
    if not thumb.exists():
        from PIL import Image
        with Image.open(out) as im:
            # 3:2 centre crop for cards
            w, h = im.size
            tw, th = (w, round(w * 2 / 3)) if h >= w * 2 / 3 else (round(h * 3 / 2), h)
            left, top = (w - tw) // 2, (h - th) // 2
            im = im.crop((left, top, left + tw, top + th)).resize((THUMB_W, THUMB_W * 2 // 3), Image.LANCZOS)
            im.save(thumb, "JPEG", quality=JPEG_Q, optimize=True, progressive=True)
    return str(thumb.relative_to(DOCS))


def credit_html(c):
    lic = esc(c["license"])
    if c.get("license_url"):
        lic = f'<a href="{esc(c["license_url"])}" rel="license noopener">{lic}</a>'
    unknown = not c["author"].strip() or re.match(r"unknown", c["author"].strip(), re.I)
    author = "Không rõ tác giả" if unknown else esc(c["author"])
    host = urlparse(c["source"]).netloc.removeprefix("www.")
    site = "Wikimedia Commons" if host == "commons.wikimedia.org" else host
    return (f'Ảnh: {author} · {lic} · '
            f'<a href="{esc(c["source"])}" rel="noopener">nguồn: {esc(site)}</a>')


# ----------------------------------------------------------------- template --
CSS = """\
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fbfaf7;color:#1f1f1f;font:18px/1.7 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans",sans-serif}
a{color:#7a2e0e}
a:hover{color:#b04a17}
.wrap{max-width:720px;margin:0 auto;padding:0 18px}
header.site{border-bottom:1px solid #e4e0d8;background:#fff}
header.site .wrap{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:6px 18px;padding-top:14px;padding-bottom:12px}
.brand{font:700 19px/1.3 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;text-decoration:none;color:#1f1f1f}
.brand span{color:#7a2e0e}
.brand img{width:32px;height:32px;border-radius:50%;vertical-align:-8px;margin-right:9px}
nav a{font:15px system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;margin-left:14px;text-decoration:none}
nav a:first-child{margin-left:0}
h1,h2,h3{font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;line-height:1.3;color:#141414}
h1{font-size:30px;margin:28px 0 12px}
h2{font-size:22px;margin:36px 0 10px}
h3{font-size:18px;margin:0 0 6px}
.lead{font-size:20px;color:#333}
.film{font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#666}
.video{position:relative;padding-top:56.25%;margin:22px 0;background:#000;border-radius:6px;overflow:hidden}
.video iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
figure{margin:24px 0}
figure img{display:block;width:100%;height:auto;border-radius:4px;background:#eee}
figcaption{font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#555;margin-top:6px}
figcaption .credit{display:block;font-size:12.5px;color:#777;word-break:break-word}
.box{border:1px solid #e0cdb8;background:#fff6ec;border-radius:6px;padding:14px 18px;margin:30px 0}
.box h2{margin-top:0;font-size:19px}
.box .disc{font-size:14px;color:#666}
.sources{font-size:15.5px}
.sources li{margin-bottom:6px}
.note{font:14px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#666}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:18px;margin:14px 0 8px}
.card{background:#fff;border:1px solid #e4e0d8;border-radius:6px;overflow:hidden}
.card a{text-decoration:none;color:inherit;display:block;height:100%}
.card img{display:block;width:100%;height:auto;aspect-ratio:3/2;object-fit:cover;background:#eee}
.card .txt{padding:10px 12px 12px}
.card h3{font-size:16.5px;color:#7a2e0e}
.card p{margin:0;font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#555}
.updated{font:13.5px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#777;margin:-4px 0 10px}
.crumbs{font:13.5px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#777;margin:18px 0 0}
.crumbs a{color:#777}
.more{margin-top:36px}
.more .cards{grid-template-columns:repeat(auto-fill,minmax(180px,1fr))}
footer.site{margin-top:48px;border-top:1px solid #e4e0d8;background:#fff;font:14px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#555}
footer.site .wrap{padding-top:18px;padding-bottom:26px}
footer.site a{margin-right:14px}
@media (max-width:520px){body{font-size:17px}h1{font-size:25px}h2{font-size:20px}.lead{font-size:18px}}
"""


SEEN_TITLES, SEEN_DESCS = {}, {}


def page(*, title, description, path, body, root, og_image=None, og_image_alt="", og_type="website",
         ld=None, extra_head="", noindex=False):
    """path: URL path relative to site root ('' for home, 'slug/' for an article)."""
    if len(description) > DESC_MAX:
        sys.exit(f"{path or '/'}: meta description longer than {DESC_MAX} chars")
    for seen, val, what in ((SEEN_TITLES, title, "title"), (SEEN_DESCS, description, "description")):
        if val in seen and seen[val] != path:
            sys.exit(f"duplicate {what} on {path!r} and {seen[val]!r}: {val}")
        seen[val] = path
    url = BASE_URL + path
    head = []
    if noindex:
        head.append('<meta name="robots" content="noindex">')
    else:
        head.append(f'<link rel="canonical" href="{esc(url)}">')
    head += [f'<meta property="og:site_name" content="{esc(SITE_NAME)}">',
             '<meta property="og:locale" content="vi_VN">',
             f'<meta property="og:type" content="{og_type}">',
             f'<meta property="og:title" content="{esc(title)}">',
             f'<meta property="og:description" content="{esc(description)}">']
    if not noindex:
        head.append(f'<meta property="og:url" content="{esc(url)}">')
    if og_image:
        w, h = image_size(og_image)
        head += [f'<meta property="og:image" content="{esc(BASE_URL + og_image)}">',
                 '<meta property="og:image:type" content="image/jpeg">',
                 f'<meta property="og:image:width" content="{w}">',
                 f'<meta property="og:image:height" content="{h}">']
        if og_image_alt:
            head.append(f'<meta property="og:image:alt" content="{esc(og_image_alt)}">')
    head += ['<meta name="twitter:card" content="summary_large_image">',
             f'<meta name="twitter:title" content="{esc(title)}">',
             f'<meta name="twitter:description" content="{esc(description)}">']
    if og_image:
        head.append(f'<meta name="twitter:image" content="{esc(BASE_URL + og_image)}">')
    if extra_head:
        head.append(extra_head)
    if ld:
        head.append(jsonld(ld))
    head_html = "\n".join(head)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
{head_html}
<link rel="icon" type="image/png" href="{root}logo.png">
<link rel="apple-touch-icon" href="{root}logo.png">
<link rel="stylesheet" href="{root}style.css">
</head>
<body>
<header class="site"><div class="wrap">
<a class="brand" href="{root}"><img src="{root}logo.png" alt="" width="32" height="32">Phim và đời thật <span>— Gin Motivation Review</span></a>
<nav><a href="{root}">Trang chủ</a><a href="{root}gioi-thieu/">Giới thiệu</a><a href="{YOUTUBE_CHANNEL}" rel="noopener">YouTube</a></nav>
</div></header>
<main class="wrap">
{body}
</main>
<footer class="site"><div class="wrap">
<p>Theo dõi Gin Motivation Review:
<a href="{YOUTUBE_CHANNEL}" rel="noopener">YouTube</a>
<a href="{TIKTOK}" rel="noopener">TikTok</a>
<a href="{FACEBOOK}" rel="noopener">Facebook</a>
<a href="{INSTAGRAM}" rel="noopener">Instagram</a></p>
<p>Ảnh tư liệu thuộc phạm vi công cộng hoặc giấy phép Creative Commons (ghi nguồn dưới từng ảnh). Không sử dụng cảnh phim hay áp phích phim. <a href="{root}gioi-thieu/">Giới thiệu và công bố</a></p>
</div></footer>
</body>
</html>
"""


def word_count(art):
    return sum(len(strip_inline(b[1]).split()) for b in art["blocks"] if b[0] == "p") + len(art["summary"].split())


def prepare_images(art, credits):
    """Import/resolve every image of an article; sets art['image'] (first image) and art['thumb'] (card)."""
    imgs = [ensure_image(art["slug"], b[1], credits) for b in art["blocks"] if b[0] == "img"]
    if not imgs:
        sys.exit(f"{art['slug']}: needs at least one image")
    art["image"] = imgs[0][0]
    art["thumb"] = ensure_thumb(art["image"])
    art["og"] = ensure_og(art["image"])


def card_html(a, root, eager=False, summary=True):
    tw, th = image_size(a["thumb"])
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    txt = f'<p>{esc(short_summary(a["summary"]))}</p>' if summary else ""
    return (f'<div class="card"><a href="{root}{a["slug"]}/"><img src="{root}{a["thumb"]}" '
            f'alt="{esc(strip_inline(a["title"]))}" {load} decoding="async" width="{tw}" height="{th}">'
            f'<div class="txt"><h3>{inline(a["title"])}</h3>{txt}</div></a></div>')


def related(art, arts, n=3):
    """n other articles: same group first (in reading order after this one), then other groups."""
    order = [s for _, _, ss in PLAYLISTS for s in ss]
    group = next(ss for _, _, ss in PLAYLISTS if art["slug"] in ss)
    i = group.index(art["slug"])
    same = group[i + 1:] + group[:i]
    j = order.index(art["slug"])
    rest = [s for s in order[j + 1:] + order[:j] if s not in group]
    return [arts[s] for s in (same + rest)[:n]]


def article_ld(art):
    url = BASE_URL + art["slug"] + "/"
    vid = art["video_id"]
    title = strip_inline(art["title"])
    pid, gname = art["group"]
    org = {"@type": "Organization", "@id": BASE_URL + "#org", "name": ORG_NAME, "url": BASE_URL, "logo": logo_ld()}
    video = {
        "@type": "VideoObject", "@id": url + "#video",
        "name": title, "description": art["description"],
        "thumbnailUrl": [f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"],
        "uploadDate": art["uploaded"],
        "embedUrl": f"https://www.youtube-nocookie.com/embed/{vid}",
        "contentUrl": f"https://www.youtube.com/watch?v={vid}",
        "inLanguage": "vi", "publisher": org,
    }
    article = {
        "@type": "Article", "@id": url + "#article",
        "headline": title[:110], "description": art["description"], "inLanguage": "vi",
        "datePublished": art["date"], "dateModified": art["date"],
        "author": org, "publisher": org,
        "image": [BASE_URL + art["og"]],
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "video": {"@id": url + "#video"},
    }
    crumbs = {
        "@type": "BreadcrumbList", "@id": url + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": BASE_URL},
            {"@type": "ListItem", "position": 2, "name": gname, "item": f"{BASE_URL}#{pid}"},
            {"@type": "ListItem", "position": 3, "name": title, "item": url},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [article, video, crumbs, org_ld()]}


def render_article(art, arts, credits):
    slug, root = art["slug"], "../"
    pid, gname = art["group"]
    parts = [f'<nav class="crumbs" aria-label="Breadcrumb"><a href="{root}">Trang chủ</a> › '
             f'<a href="{root}#{pid}">{esc(gname)}</a></nav>',
             f"<article>\n<h1>{inline(art['title'])}</h1>",
             f'<p class="updated">Cập nhật: <time datetime="{art["date"]}">{vn_date(art["date"])}</time></p>',
             f'<p class="lead">{inline(art["summary"])}</p>']
    if art.get("film"):
        parts.append(f'<p class="film">{inline(art["film"])}</p>')
    vid = art["video_id"]
    parts.append(
        f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{esc(vid)}" '
        f'title="{esc(strip_inline(art["title"]))} (video YouTube)" loading="lazy" '
        f'allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
        f'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>')
    first = True
    for b in art["blocks"]:
        if b[0] == "h2":
            parts.append(f"<h2>{inline(b[1])}</h2>")
        elif b[0] == "p":
            parts.append(f"<p>{inline(b[1])}</p>")
        else:
            web, c = ensure_image(slug, b[1], credits)
            w, h = image_size(web)
            load = "" if first else ' loading="lazy"'
            first = False
            parts.append(
                f'<figure><img src="{root}{web}" alt="{esc(strip_inline(b[2]))}" width="{w}" height="{h}"{load} decoding="async">'
                f'<figcaption>{inline(b[2])}<span class="credit">{credit_html(c)}</span></figcaption></figure>')
    if art.get("affiliate_url"):
        parts.append(
            f'<aside class="box"><h2>Sách liên quan</h2><p><a href="{esc(art["affiliate_url"])}" '
            f'rel="sponsored nofollow noopener" target="_blank">{inline(art["affiliate_label"])}</a></p>'
            + (f'<p><a href="{esc(art["affiliate2_url"])}" rel="sponsored nofollow noopener" target="_blank">'
               f'{inline(art["affiliate2_label"])}</a></p>' if art.get("affiliate2_url") else "") +
            f'<p class="disc">{esc(AFFILIATE_DISCLOSURE)}</p></aside>')
    srcs = "".join(f"<li>{inline(s)}</li>" for s in art.get("sources", []))
    parts.append(f'<section class="sources"><h2>Nguồn tham khảo</h2><ul>{srcs}</ul></section>')
    parts.append('<p class="note">Bài viết có tiết lộ nội dung phim. Ảnh trong bài là ảnh tư liệu hoặc ảnh minh hoạ, '
                 'không phải cảnh trong phim. Video trên YouTube dùng giọng đọc tổng hợp (TTS).</p>')
    parts.append("</article>")
    cards = "".join(card_html(r, root, summary=False) for r in related(art, arts))
    parts.append(f'<section class="more"><h2>Đọc tiếp</h2><div class="cards">{cards}</div></section>')
    parts.append(f'<p><a href="{root}">← Tất cả bài viết</a></p>')
    published = f'<meta property="article:published_time" content="{art["date"]}">\n' \
                f'<meta property="article:modified_time" content="{art["date"]}">'
    return page(title=f"{strip_inline(art['title'])} | Gin Motivation Review",
                description=art["description"], path=f"{slug}/", body="\n".join(parts),
                root=root, og_image=art["og"], og_image_alt=strip_inline(art["title"]), og_type="article",
                ld=article_ld(art), extra_head=published)


def short_summary(s, limit=150):
    s = strip_inline(s)
    first = re.split(r"(?<=[.?!])\s", s, maxsplit=1)[0]
    if len(first) <= limit:
        return first
    return first[:limit].rsplit(" ", 1)[0] + "…"


def render_index(arts):
    out = [f"<h1>Phim và đời thật</h1>",
           '<p class="lead">Những câu chuyện có thật đằng sau các bộ phim: điều gì là thật, điều gì được '
           'điện ảnh kịch tính hoá, và bài học còn lại. Mỗi bài đi kèm video trên kênh YouTube '
           'Gin Motivation Review.</p>']
    first_card = True
    for pid, name, slugs in PLAYLISTS:
        out.append(f'<section id="{pid}"><h2>{esc(name)}</h2><div class="cards">')
        for s in slugs:
            out.append(card_html(arts[s], "", eager=first_card))
            first_card = False
        out.append("</div></section>")
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": BASE_URL + "#website", "url": BASE_URL, "name": SITE_NAME,
         "description": SITE_DESC, "inLanguage": "vi", "publisher": {"@id": BASE_URL + "#org"}},
        org_ld(),
    ]}
    return page(title=SITE_NAME, description=SITE_DESC, path="", body="\n".join(out), root="",
                og_image=ensure_home_og(), og_image_alt=SITE_NAME, ld=ld)


def render_404():
    groups = "".join(f'<li><a href="/#{pid}">{esc(name)}</a> ({len(ss)} bài)</li>' for pid, name, ss in PLAYLISTS)
    body = f"""<h1>Không tìm thấy trang</h1>
<p class="lead">Trang bạn tìm không tồn tại hoặc đã được chuyển đi.</p>
<p><a href="/">← Về trang chủ Phim và đời thật</a></p>
<h2>Các chủ đề</h2>
<ul>{groups}</ul>
<p>Hoặc xem video trên <a href="{YOUTUBE_CHANNEL}" rel="noopener">kênh YouTube Gin Motivation Review</a>.</p>"""
    # GitHub Pages serves this file at any missing URL, so links must be root-absolute.
    return page(title=f"Không tìm thấy trang | {SITE_NAME}",
                description="Trang không tồn tại. Quay về trang chủ Phim và đời thật hoặc chọn một chủ đề.",
                path="404.html", body=body, root="/", noindex=True)


def render_about():
    body = f"""<h1>Giới thiệu</h1>
<p class="lead"><strong>Phim và đời thật</strong> là trang bài viết của kênh YouTube
<a href="{YOUTUBE_CHANNEL}" rel="noopener">Gin Motivation Review</a>.</p>
<h2>Kênh làm gì</h2>
<p>Mỗi video kể lại câu chuyện có thật đằng sau một bộ phim: những sứ mệnh không gian, các thiên tài khoa học,
những người bình thường làm điều phi thường. Chúng tôi tách bạch điều đã xảy ra ngoài đời với điều bộ phim
kịch tính hoá hoặc hư cấu, rồi rút ra một bài học nhỏ cho mỗi chương. Bài viết trên trang này được biên tập lại
từ kịch bản của từng video, dựa trên các nguồn được liệt kê ở cuối bài.</p>
<h2>Hình ảnh</h2>
<p>Video và bài viết không dùng cảnh phim, áp phích hay ảnh diễn viên. Hình ảnh là ảnh tư liệu lưu trữ thuộc
phạm vi công cộng (ví dụ ảnh của NASA, Cục Lưu trữ Quốc gia Mỹ, Thư viện Quốc hội Mỹ) hoặc ảnh có giấy phép
Creative Commons cho phép dùng lại (CC0, CC BY), chủ yếu lấy từ Wikimedia Commons. Dưới mỗi ảnh có ghi tác giả,
giấy phép và đường dẫn tới trang gốc. Nhiều ảnh mang tính minh hoạ và được ghi rõ như vậy.</p>
<h2>Giọng đọc</h2>
<p>Lời kể trong video là giọng đọc tổng hợp (text-to-speech), không phải giọng người thật.</p>
<h2>Liên kết tiếp thị</h2>
<p>Một số bài có mục “Sách liên quan” với liên kết tiếp thị liên kết (affiliate). Nếu bạn mua qua liên kết đó,
trang nhận một khoản hoa hồng nhỏ, giá bạn trả không đổi. Các liên kết này được đánh dấu rõ trong bài.</p>
<h2>Quyền riêng tư</h2>
<p>Trang không dùng công cụ phân tích, không đặt cookie và không tải mã JavaScript bên ngoài. Video nhúng dùng
chế độ bảo mật nâng cao của YouTube (youtube-nocookie.com).</p>
<h2>Liên hệ</h2>
<p>Góp ý, đính chính hoặc đề xuất phim: hãy để lại bình luận trên
<a href="{YOUTUBE_CHANNEL}" rel="noopener">kênh YouTube Gin Motivation Review</a>.</p>"""
    return page(title=f"Giới thiệu | {SITE_NAME}",
                description="Kênh Gin Motivation Review làm gì, nguồn ảnh, giọng đọc tổng hợp và công bố liên kết tiếp thị.",
                path="gioi-thieu/", body=body, root="../")


# -------------------------------------------------------------------- build --
def main():
    credits = load_credits()
    slugs = [s for _, _, ss in PLAYLISTS for s in ss]
    arts = {}
    for s in slugs:
        p = CONTENT / f"{s}.md"
        if not p.exists():
            sys.exit(f"missing {p}")
        a = parse_article(p)
        for k in ("title", "video_id", "summary"):
            if not a.get(k):
                sys.exit(f"{p}: missing '{k}'")
        a["description"] = meta_description(a.get("description") or a["summary"])
        a["date"] = valid_date(a.get("date") or DEFAULT_DATE, f"{p} date")
        a["uploaded"] = valid_date(a.get("uploaded") or DEFAULT_DATE, f"{p} uploaded")
        a["group"] = next((pid, name) for pid, name, ss in PLAYLISTS if s in ss)
        arts[s] = a
    DOCS.mkdir(exist_ok=True)
    ensure_logo()
    for a in arts.values():
        prepare_images(a, credits)
    for s, a in arts.items():
        (DOCS / s).mkdir(exist_ok=True)
        (DOCS / s / "index.html").write_text(render_article(a, arts, credits), encoding="utf-8")
        print(f"{s:22} {word_count(a):5d} words  {sum(1 for b in a['blocks'] if b[0] == 'img')} images")
    used_keys = {f"{s}/{b[1]}" for s, a in arts.items() for b in a["blocks"] if b[0] == "img"}
    credits = {k: v for k, v in credits.items() if k in used_keys}
    CREDITS_FILE.write_text(json.dumps(credits, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (DOCS / "index.html").write_text(render_index(arts), encoding="utf-8")
    (DOCS / "gioi-thieu").mkdir(exist_ok=True)
    (DOCS / "gioi-thieu" / "index.html").write_text(render_about(), encoding="utf-8")
    (DOCS / "404.html").write_text(render_404(), encoding="utf-8")
    (DOCS / "style.css").write_text(CSS, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    host = BASE_URL.split("//", 1)[1].strip("/")
    if "PLACEHOLDER" not in host and "github.io" not in host:
        (DOCS / "CNAME").write_text(host + "\n", encoding="utf-8")  # GitHub Pages custom domain
    (DOCS / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}sitemap.xml\n", encoding="utf-8")
    newest = max(a["date"] for a in arts.values())
    urls = [("", newest)] + [(f"{s}/", arts[s]["date"]) for s in slugs] + [("gioi-thieu/", DEFAULT_DATE)]
    (DOCS / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{esc(BASE_URL + u)}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls)
        + "</urlset>\n", encoding="utf-8")
    # drop images no longer referenced
    used = {a[k] for a in arts.values() for k in ("image", "thumb", "og")}
    used |= {f"img/{s}/{Path(b[1]).stem}.jpg" for s, a in arts.items() for b in a["blocks"] if b[0] == "img"}
    for f in (DOCS / "img").glob("*/*.jpg"):
        if str(f.relative_to(DOCS)) not in used:
            f.unlink()
    print(f"built {len(arts)} articles into {DOCS}")


if __name__ == "__main__":
    main()

# Article format (content/<slug>.md):
# ---
# title: Tiêu đề bài
# video_id: YouTube ID
# summary: Đoạn mở đầu (cũng dùng cho thẻ ở trang chủ)
# description: (tuỳ chọn) meta description; mặc định là các câu đầu của summary (≤160 ký tự)
# date: (tuỳ chọn) YYYY-MM-DD, ngày cập nhật bài (datePublished/dateModified, sitemap lastmod)
# uploaded: (tuỳ chọn) YYYY-MM-DD, ngày đăng video YouTube (VideoObject.uploadDate)
# film: (tuỳ chọn) dòng thông tin phim
# affiliate_url: (tuỳ chọn)
# affiliate_label: (tuỳ chọn)
# affiliate2_url / affiliate2_label: (tuỳ chọn) liên kết thứ hai trong khối "Sách liên quan"
# sources:
# - nguồn 1
# - nguồn 2
# ---
# ## Tiêu đề chương
# Đoạn văn. *nghiêng*, **đậm**.
#
# ![Chú thích ảnh](ten-file-trong-assets.jpg)
