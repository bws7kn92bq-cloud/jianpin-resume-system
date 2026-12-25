"""简历原始文件：本机保存、转成 PDF、逐页出图、在页面上定位引用原文。

目录：<数据库同名>_files/<简历id>/orig.*（原件）、view.pdf（Word 等转换后）、pN.png（页面图缓存）。
Word 用本机 LibreOffice 转换，不联网；没装 LibreOffice 时返回 None，界面退回文字版。
"""
from __future__ import annotations

import email
import html as _html
import os
import re
import shutil
import subprocess
import threading
import unicodedata

from . import db

IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}  # .heic 能识别文字，但不能出图，界面退回文字版
OFFICE = {".docx", ".doc", ".rtf", ".wps", ".odt"}
HTML = {".html", ".htm", ".mht", ".mhtml"}
RID = re.compile(r"^[0-9a-f]{12}$")
LOCK = threading.RLock()        # PyMuPDF 不是线程安全的
_SO_LOCK = threading.Lock()     # LibreOffice 一次只转一份
MAX_PAGES = 30


def root() -> str:
    return os.path.splitext(os.path.abspath(db.DB_PATH))[0] + "_files"


def _dir(rid: str) -> str:
    if not RID.match(rid):
        raise ValueError("bad id")
    return os.path.join(root(), rid)


def save(rid: str, filename: str, data: bytes):
    d = _dir(rid)
    os.makedirs(d, mode=0o700, exist_ok=True)
    ext = os.path.splitext(filename or "")[1].lower()
    ext = ext if re.match(r"^\.[a-z0-9]{1,6}$", ext) else ".bin"
    with open(os.path.join(d, "orig" + ext), "wb") as f:
        f.write(data)


def orig(rid: str) -> str | None:
    d = _dir(rid)
    if os.path.isdir(d):
        for n in os.listdir(d):
            if n.startswith("orig."):
                return os.path.join(d, n)
    return None


def remove(rid: str):
    d = _dir(rid)
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)


def remove_all():
    """只删本程序建的简历目录（12 位十六进制名），不碰其他东西。"""
    if os.path.isdir(root()):
        for n in os.listdir(root()):
            if RID.match(n):
                remove(n)


# ------------------------------------------------------------------ 转 PDF
def _soffice() -> str | None:
    for p in (os.getenv("JIANPIN_SOFFICE"), shutil.which("soffice"), "/Applications/LibreOffice.app/Contents/MacOS/soffice",
              shutil.which("libreoffice")):
        if p and os.path.exists(p):
            return p
    return None


def _profile() -> str:
    """独立的 LibreOffice 配置：禁宏、禁止加载文档里引用的外部资源（防追踪图）。"""
    prof = os.path.join(root(), "_soffice")
    user = os.path.join(prof, "user")
    xcu = os.path.join(user, "registrymodifications.xcu")
    if not os.path.exists(xcu):
        os.makedirs(user, mode=0o700, exist_ok=True)
        item = ('<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="{}" oor:op="fuse">'
                '<value>true</value></prop></item>')
        with open(xcu, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
                    'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                    + item.format("DisableMacrosExecution") + item.format("BlockUntrustedRefererLinks") + "</oor:items>")
    return prof


# Word 里常见的中文字体 → macOS 自带的同类字体。Mac 版 LibreOffice 走 fontconfig，
# 默认找不到任何系统字体，中文全变成空白或方框，所以要自己告诉它字体在哪、怎么替换。
_CJK_ALIAS = {
    "Songti SC": ["宋体", "SimSun", "新宋体", "NSimSun", "宋体-简", "华文宋体", "STSong", "方正书宋_GBK"],
    "STFangsong": ["仿宋", "FangSong", "仿宋_GB2312", "华文仿宋", "方正仿宋_GBK"],
    "Kaiti SC": ["楷体", "KaiTi", "楷体_GB2312", "华文楷体", "STKaiti", "方正楷体_GBK"],
    "Heiti SC": ["黑体", "SimHei", "华文黑体", "方正黑体_GBK"],
    "PingFang SC": ["微软雅黑", "Microsoft YaHei", "Microsoft YaHei UI", "等线", "DengXian", "苹方", "思源黑体",
                    "Source Han Sans SC", "Noto Sans SC", "阿里巴巴普惠体", "sans-serif"],
}


def _fontconf() -> str:
    path = os.path.join(_profile(), "fonts.conf")
    if not os.path.exists(path):
        dirs = ["/System/Library/Fonts", "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
                "/usr/share/fonts", "/usr/local/share/fonts"]
        assets = "/System/Library/AssetsV2"
        if os.path.isdir(assets):  # 苹方、仿宋、楷体等按需下载的字体
            dirs += [os.path.join(assets, d) for d in sorted(os.listdir(assets)) if d.startswith("com_apple_MobileAsset_Font")]
        x = ['<?xml version="1.0"?>', '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">', "<fontconfig>"]
        x += [f"  <dir>{_html.escape(d)}</dir>" for d in dirs if os.path.isdir(d)]
        x.append(f"  <cachedir>{_html.escape(os.path.join(_profile(), 'fccache'))}</cachedir>")
        for to, names in _CJK_ALIAS.items():
            for n in names:
                x.append(f'  <alias binding="same"><family>{_html.escape(n)}</family><prefer><family>{to}</family>'
                         f'<family>PingFang SC</family><family>Hiragino Sans GB</family></prefer></alias>')
        # 其余没指定或认不出的字体：中文退到苹方，不让 fontconfig 随便挑一个手写体
        x.append('  <match target="pattern"><edit name="family" mode="append_last"><string>PingFang SC</string>'
                 '<string>Hiragino Sans GB</string></edit></match>')
        x.append("</fontconfig>")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(x))
    return path


def _office_pdf(src: str, out: str) -> bool:
    so = _soffice()
    if not so:
        return False
    env = {**os.environ, "FONTCONFIG_FILE": _fontconf()}
    tmp = os.path.join(os.path.dirname(out), "_conv")
    with _SO_LOCK:
        if os.path.exists(out):
            return True
        try:
            os.makedirs(tmp, exist_ok=True)
            subprocess.run([so, f"-env:UserInstallation=file://{_profile()}", "--headless", "--norestore", "--convert-to", "pdf",
                            "--outdir", tmp, src], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=90, env=env)
            made = os.path.join(tmp, "orig.pdf")
            if os.path.exists(made):
                os.replace(made, out)
                return True
        except (subprocess.TimeoutExpired, OSError):
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return False


def _html_source(path: str) -> str:
    raw = open(path, "rb").read()
    if path.endswith((".mht", ".mhtml")):
        for part in email.message_from_bytes(raw).walk():
            if part.get_content_type() == "text/html":
                raw = part.get_payload(decode=True) or b""
                cs = part.get_content_charset()
                break
        else:
            cs = None
    else:
        m = re.search(rb"charset=[\"']?([\w-]+)", raw[:2000])
        cs = m.group(1).decode() if m else None
    for enc in (cs, "utf-8", "gb18030"):
        if enc:
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
    return raw.decode("utf-8", errors="ignore")


def _html_pdf(src: str, out: str) -> bool:
    """网页/邮件正文：去掉脚本、样式、图片和外链后在本地排版，不发任何网络请求。"""
    import fitz
    h = _html_source(src)
    h = re.sub(r"(?is)<(script|style|head|iframe|object|svg)\b.*?</\1>", "", h)
    h = re.sub(r"(?is)<(img|link|meta|base|input)\b[^>]*>", "", h)
    h = re.sub(r"(?is)\s(style|class|id|on\w+|background|bgcolor|width|height)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", h)
    h = re.sub(r"(?is)</?(html|body|!doctype)[^>]*>", "", h)
    return _story(h, out)


def _text_pdf(src: str, out: str) -> bool:
    raw = open(src, "rb").read()
    for enc in ("utf-8", "gb18030"):
        try:
            t = raw.decode(enc)
            break
        except UnicodeDecodeError:
            t = raw.decode("utf-8", errors="ignore")
    return _story("".join(f"<p>{_html.escape(l) or '&nbsp;'}</p>" for l in t.splitlines()), out)


def _story(body: str, out: str) -> bool:
    import fitz
    with LOCK:
        try:
            css = "body{font-family:sans-serif;font-size:10.5pt;line-height:1.5}p{margin:0 0 3pt 0}td{padding:2pt 6pt 2pt 0}"
            st = fitz.Story(html=f"<body>{body}</body>", user_css=css)
            tmp = out + ".tmp"
            w = fitz.DocumentWriter(tmp)
            page = fitz.paper_rect("a4")
            for _ in range(MAX_PAGES):
                dev = w.begin_page(page)
                more, _r = st.place(page + (48, 48, -48, -48))
                st.draw(dev)
                w.end_page()
                if not more:
                    break
            w.close()
            os.replace(tmp, out)
            return True
        except Exception:
            return False


def view_pdf(rid: str) -> str | None:
    """可直接看的 PDF 路径；转换失败返回 None。第一次会慢，之后用缓存。"""
    o = orig(rid)
    if not o:
        return None
    ext = os.path.splitext(o)[1]
    if ext == ".pdf":
        return o
    out = os.path.join(_dir(rid), "view.pdf")
    if os.path.exists(out):
        return out
    ok = False
    if ext in OFFICE:
        ok = _office_pdf(o, out)
    elif ext in HTML:
        ok = _html_pdf(o, out)
    elif ext == ".txt" or ext == ".md":
        ok = _text_pdf(o, out)
    elif ext in IMG:
        import fitz
        with LOCK:
            try:
                with fitz.open(o) as im:
                    blob = im.convert_to_pdf()
                with open(out, "wb") as f:
                    f.write(blob)
                ok = True
            except Exception:
                ok = False
    return out if ok and os.path.exists(out) else None


# ------------------------------------------------------------------ 页面图
def pages(rid: str) -> list[dict]:
    import fitz
    p = view_pdf(rid)
    if not p:
        return []
    with LOCK:
        try:
            with fitz.open(p) as d:
                if d.needs_pass:
                    return []
                return [{"w": round(pg.rect.width, 1), "h": round(pg.rect.height, 1)} for pg in d][:MAX_PAGES]
        except Exception:
            return []


def page_png(rid: str, n: int) -> str | None:
    import fitz
    p = view_pdf(rid)
    if not p or not 0 <= n < MAX_PAGES:
        return None
    out = os.path.join(_dir(rid), f"p{n}.png")
    with LOCK:
        if os.path.exists(out):
            return out
        try:
            with fitz.open(p) as d:
                if n >= d.page_count:
                    return None
                pg = d[n]
                zoom = min(2.2, 1800 / max(pg.rect.width, 1))
                pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).save(out)
            return out
        except Exception:
            return None


# ------------------------------------------------------------------ 引用定位
def _n(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).lower()


def _chars(page) -> tuple[str, list]:
    txt, box = [], []
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            for sp in l["spans"]:
                for ch in sp["chars"]:
                    for x in _n(ch["c"]):
                        txt.append(x)
                        box.append(ch["bbox"])
    return "".join(txt), box


def _rects(boxes: list) -> list:
    """相邻字符合并成按行的矩形。"""
    out = []
    for x0, y0, x1, y1 in boxes:
        if out and abs(out[-1][1] - y0) < 3 and -2 <= x0 - out[-1][2] < 14:
            r = out[-1]
            r[2], r[3], r[1] = max(r[2], x1), max(r[3], y1), min(r[1], y0)
        else:
            out.append([x0, y0, x1, y1])
    return out


def marks(rid: str, quotes: list[tuple[str, str]]) -> list[dict]:
    """quotes: [(条目 id, 引用文字)] → [{c, page, rects:[[x0,y0,x1,y1] 百分比]}]。扫描件没有文字层，返回空。"""
    import fitz
    p = view_pdf(rid)
    if not p or not quotes:
        return []
    out = []
    with LOCK:
        try:
            with fitz.open(p) as d:
                pgs = [(_chars(pg), pg.rect.width, pg.rect.height) for pg in list(d)[:MAX_PAGES]]
        except Exception:
            return []
    for cid, q in quotes:
        parts = [_n(x) for x in re.split(r"\[[^\]]*已隐去\]", q)]
        for part in (x for x in parts if len(x) >= 2):
            todo = [part]
            if not any(part in t for (t, _), _, _ in pgs):  # 整段找不到（双栏、跨页）：按短句找
                todo = [y for y in re.split(r"[,，。;；:：、]", part) if len(y) >= 5]
            for t in todo:
                for n, ((txt, box), w, h) in enumerate(pgs):
                    i = txt.find(t)
                    if i >= 0:
                        out.append({"c": cid, "page": n, "rects": [[round(a / w * 100, 2), round(b / h * 100, 2), round(c / w * 100, 2),
                                                                   round(e / h * 100, 2)] for a, b, c, e in _rects(box[i:i + len(t)])]})
                        break
    return out
