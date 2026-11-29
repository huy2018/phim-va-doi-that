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
BASE_URL = "https://phim.gindevops.io.vn/"

SITE_NAME = "Phim và đời thật — Gin Motivation Review"
SITE_DESC = ("Bài viết tiếng Việt về những câu chuyện có thật đằng sau các bộ phim: "
             "không gian, thiên tài khoa học, người thường làm điều phi thường.")
YOUTUBE_CHANNEL = "https://www.youtube.com/channel/UCP5FkT8KXHW6ImOF87FyB7g"
TIKTOK = "https://www.tiktok.com/@ginmotivationreview"
FACEBOOK = "https://www.facebook.com/ginmotivationreview"
AFFILIATE_DISCLOSURE = ("(Link tiếp thị liên kết: trang nhận một khoản hoa hồng nhỏ "
                        "nếu bạn mua, giá không đổi.)")

PLAYLISTS = [
    ("khong-gian", "Không gian có thật",
     ["october-sky", "the-right-stuff", "hidden-figures", "first-man", "apollo-13", "apollo-11"]),
    ("thien-tai", "Thiên tài khoa học có thật",
     ["imitation-game", "ramanujan", "theory-of-everything", "radioactive"]),
    ("nguoi-thuong", "Người thường làm điều phi thường",
     ["hacksaw-ridge", "sully", "gandhi", "unbroken", "lincoln", "hershey"]),
    ("chau-a", "Châu Á có thật", ["hachi", "thirteen-lives"]),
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
footer.site{margin-top:48px;border-top:1px solid #e4e0d8;background:#fff;font:14px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#555}
footer.site .wrap{padding-top:18px;padding-bottom:26px}
footer.site a{margin-right:14px}
@media (max-width:520px){body{font-size:17px}h1{font-size:25px}h2{font-size:20px}.lead{font-size:18px}}
"""


def page(*, title, description, path, body, root, og_image=None, og_type="website"):
    """path: URL path relative to site root ('' for home, 'slug/' for an article)."""
    url = BASE_URL + path
    og_img = f'\n<meta property="og:image" content="{esc(BASE_URL + og_image)}">' if og_image else ""
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:locale" content="vi_VN">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(url)}">{og_img}
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="{root}style.css">
</head>
<body>
<header class="site"><div class="wrap">
<a class="brand" href="{root}">Phim và đời thật <span>— Gin Motivation Review</span></a>
<nav><a href="{root}">Trang chủ</a><a href="{root}gioi-thieu/">Giới thiệu</a><a href="{YOUTUBE_CHANNEL}" rel="noopener">YouTube</a></nav>
</div></header>
<main class="wrap">
{body}
</main>
<footer class="site"><div class="wrap">
<p>Theo dõi Gin Motivation Review:
<a href="{YOUTUBE_CHANNEL}" rel="noopener">YouTube</a>
<a href="{TIKTOK}" rel="noopener">TikTok</a>
<a href="{FACEBOOK}" rel="noopener">Facebook</a></p>
<p>Ảnh tư liệu thuộc phạm vi công cộng hoặc giấy phép Creative Commons (ghi nguồn dưới từng ảnh). Không sử dụng cảnh phim hay áp phích phim. <a href="{root}gioi-thieu/">Giới thiệu và công bố</a></p>
</div></footer>
</body>
</html>
"""


def word_count(art):
    return sum(len(strip_inline(b[1]).split()) for b in art["blocks"] if b[0] == "p") + len(art["summary"].split())


def render_article(art, credits):
    slug, root = art["slug"], "../"
    parts = [f"<article>\n<h1>{inline(art['title'])}</h1>",
             f'<p class="lead">{inline(art["summary"])}</p>']
    if art.get("film"):
        parts.append(f'<p class="film">{inline(art["film"])}</p>')
    vid = art["video_id"]
    parts.append(
        f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{esc(vid)}" '
        f'title="{esc(strip_inline(art["title"]))} (video YouTube)" loading="lazy" '
        f'allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
        f'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>')
    first_img = None
    for b in art["blocks"]:
        if b[0] == "h2":
            parts.append(f"<h2>{inline(b[1])}</h2>")
        elif b[0] == "p":
            parts.append(f"<p>{inline(b[1])}</p>")
        else:
            web, c = ensure_image(slug, b[1], credits)
            first_img = first_img or web
            parts.append(
                f'<figure><img src="{root}{web}" alt="{esc(strip_inline(b[2]))}" loading="lazy" decoding="async">'
                f'<figcaption>{inline(b[2])}<span class="credit">{credit_html(c)}</span></figcaption></figure>')
    if art.get("affiliate_url"):
        parts.append(
            f'<aside class="box"><h2>Sách liên quan</h2><p><a href="{esc(art["affiliate_url"])}" '
            f'rel="sponsored nofollow noopener" target="_blank">{inline(art["affiliate_label"])}</a></p>'
            f'<p class="disc">{esc(AFFILIATE_DISCLOSURE)}</p></aside>')
    srcs = "".join(f"<li>{inline(s)}</li>" for s in art.get("sources", []))
    parts.append(f'<section class="sources"><h2>Nguồn tham khảo</h2><ul>{srcs}</ul></section>')
    parts.append('<p class="note">Bài viết có tiết lộ nội dung phim. Ảnh trong bài là ảnh tư liệu hoặc ảnh minh hoạ, '
                 'không phải cảnh trong phim. Video trên YouTube dùng giọng đọc tổng hợp (TTS).</p>')
    parts.append(f'<p><a href="{root}">← Tất cả bài viết</a></p>\n</article>')
    if not first_img:
        sys.exit(f"{slug}: needs at least one image")
    art["thumb"], art["image"] = ensure_thumb(first_img), first_img
    return page(title=f"{strip_inline(art['title'])} | Gin Motivation Review",
                description=art["description"], path=f"{slug}/", body="\n".join(parts),
                root=root, og_image=first_img, og_type="article")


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
    for pid, name, slugs in PLAYLISTS:
        out.append(f'<section id="{pid}"><h2>{esc(name)}</h2><div class="cards">')
        for s in slugs:
            a = arts[s]
            out.append(f'<div class="card"><a href="{s}/"><img src="{a["thumb"]}" alt="" loading="lazy" '
                       f'width="{THUMB_W}" height="{THUMB_W * 2 // 3}"><div class="txt"><h3>{inline(a["title"])}</h3>'
                       f'<p>{esc(short_summary(a["summary"]))}</p></div></a></div>')
        out.append("</div></section>")
    first = arts[PLAYLISTS[0][2][0]]
    return page(title=SITE_NAME, description=SITE_DESC, path="", body="\n".join(out), root="",
                og_image=first["image"])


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
        a.setdefault("description", short_summary(a["summary"], 155))
        arts[s] = a
    DOCS.mkdir(exist_ok=True)
    for s, a in arts.items():
        (DOCS / s).mkdir(exist_ok=True)
        (DOCS / s / "index.html").write_text(render_article(a, credits), encoding="utf-8")
        print(f"{s:22} {word_count(a):5d} words  {sum(1 for b in a['blocks'] if b[0] == 'img')} images")
    used_keys = {f"{s}/{b[1]}" for s, a in arts.items() for b in a["blocks"] if b[0] == "img"}
    credits = {k: v for k, v in credits.items() if k in used_keys}
    CREDITS_FILE.write_text(json.dumps(credits, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (DOCS / "index.html").write_text(render_index(arts), encoding="utf-8")
    (DOCS / "gioi-thieu").mkdir(exist_ok=True)
    (DOCS / "gioi-thieu" / "index.html").write_text(render_about(), encoding="utf-8")
    (DOCS / "style.css").write_text(CSS, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    host = BASE_URL.split("//", 1)[1].strip("/")
    if "PLACEHOLDER" not in host and "github.io" not in host:
        (DOCS / "CNAME").write_text(host + "\n", encoding="utf-8")  # GitHub Pages custom domain
    (DOCS / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}sitemap.xml\n", encoding="utf-8")
    urls = [""] + [f"{s}/" for s in slugs] + ["gioi-thieu/"]
    (DOCS / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{esc(BASE_URL + u)}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    # drop images no longer referenced
    used = {a["image"] for a in arts.values()} | {a["thumb"] for a in arts.values()}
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
# description: (tuỳ chọn) meta description; mặc định là câu đầu của summary
# film: (tuỳ chọn) dòng thông tin phim
# affiliate_url: (tuỳ chọn)
# affiliate_label: (tuỳ chọn)
# sources:
# - nguồn 1
# - nguồn 2
# ---
# ## Tiêu đề chương
# Đoạn văn. *nghiêng*, **đậm**.
#
# ![Chú thích ảnh](ten-file-trong-assets.jpg)
