"""简历文本提取：PDF（文字层，必要时 OCR）、Word、图片（macOS Vision 本地 OCR，不出本机）、纯文本。"""
from __future__ import annotations

import io
import re
import unicodedata

import pymupdf
import docx

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic"}


def _ocr(img) -> list:
    try:
        from ocrmac import ocrmac
    except ImportError as exc:
        raise ValueError("图片或扫描版 PDF 需要 macOS OCR；请上传可复制文字的 PDF 或 DOCX") from exc
    return ocrmac.OCR(img, language_preference=["zh-Hans", "en-US"], recognition_level="accurate").recognize()


TOP = 0.2  # 页顶这一段单独再识别一次


def _ocr_image_bytes(data: bytes) -> str:
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGB")
    res = _ocr(img)
    # 整页识别时，Vision 常漏掉页顶单独一行、字号偏大的姓名（如「郑梦洁」）。把页顶裁出来再认一次，补上整页没认出的行。
    cut = max(1, int(img.height * TOP))
    for text, conf, (x, y, w, h) in _ocr(img.crop((0, 0, img.width, cut))):
        fy, fh = 1 - TOP + y * TOP, h * TOP   # 换算回整页坐标（原点在左下）
        if not any(fy < by + bh and by < fy + fh and x < bx + bw and bx < x + w for _t, _c, (bx, by, bw, bh) in res):
            res.append((text, conf, (x, fy, w, fh)))
    # res: [(text, conf, (x, y, w, h))]，y 原点在下方；按行排序
    rows = sorted(res, key=lambda r: (-round(r[2][1] + r[2][3], 2), r[2][0]))
    lines, cur, cur_y = [], [], None
    for text, _conf, (x, y, w, h) in rows:
        top = y + h
        if cur_y is not None and abs(top - cur_y) > h * 0.6:
            lines.append(" ".join(cur)); cur = []
        cur.append(text); cur_y = top
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)


_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd\ue000-\uf8ff]")  # 字体没带对照表时，文字层里全是这类占位符


UNREADABLE = "这份 PDF 的文字显示不出来（文件里缺字体），请让候选人重发 Word 版或截图"


def _garbled(text: str) -> bool:
    """文字层有没有读成乱码：占位符超过两成，看着有很多字，其实没有内容。"""
    t = re.sub(r"[^\S\x1c-\x1f]", "", text)
    return bool(t) and len(_BAD.findall(t)) / len(t) > 0.2


def _pdf(data: bytes) -> tuple[str, str]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    parts = []
    for page in doc:
        # sort=True 按阅读顺序，双栏排版也能大致按块输出
        blocks = page.get_text("blocks", sort=True)
        parts.append("\n".join(b[4].strip() for b in blocks if b[4].strip()))
    text = "\n".join(parts)
    if len(re.sub(r"\s", "", _BAD.sub("", text))) >= 80 and not _garbled(text):
        return text, "pdf-text"
    # 扫描件，或文字层是乱码：渲染成图片后 OCR
    ocr = []
    for page in doc:
        pix = page.get_pixmap(dpi=200)
        ocr.append(_ocr_image_bytes(pix.tobytes("png")))
    out = "\n".join(ocr)
    if _garbled(text):  # 字体没嵌进文件时，转成图片也是一片方框，识别出来是「冈又叉凶区X」
        t = re.sub(r"\s", "", out)
        if not t or len(re.findall(r"[冈又叉凶区囟龱X×]", t)) / len(t) > 0.3:
            raise ValueError(UNREADABLE)
    return out, "pdf-ocr"


def _docx_raw(data: bytes) -> str:
    """直接读 XML 里所有段落（含文本框、页眉表格嵌套等），python-docx 打不开或读不到时用。
    文本框在 XML 里常有 mc:Choice / mc:Fallback 两份，只取 Choice，避免同一段字读两遍。"""
    import zipfile
    from lxml import etree
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    z = zipfile.ZipFile(io.BytesIO(data))
    name = next((n for n in z.namelist() if re.fullmatch(r"word/document\d*\.xml", n)), None)
    if not name:
        raise ValueError("Word 文件结构损坏，请另存为 PDF 后上传")
    root = etree.fromstring(z.read(name))
    for fb in root.iter(f"{{{MC}}}Fallback"):
        fb.getparent().remove(fb)
    out, seen = [], set()
    for p in root.iter(f"{{{W}}}p"):
        if any(True for _ in p.iter(f"{{{W}}}txbxContent")):
            continue  # 外层段落包着文本框，文本框里的段落会单独遍历到
        s = "".join(t.text or "" for t in p.iter(f"{{{W}}}t")).strip()
        if s:
            out.append(s)
    return "\n".join(out)


def _docx(data: bytes) -> str:
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception:  # noqa: BLE001  部分 WPS 导出的 docx 有坏引用，python-docx 打不开
        return _docx_raw(data)
    body = d.element.body
    if any(True for _ in body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}txbxContent")):
        return _docx_raw(data)  # 文本框排版：按 XML 顺序读全部段落（表格单元格也在其中）
    out = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:  # 表格型简历
        for row in t.rows:
            cells = []
            for c in row.cells:
                s = c.text.strip()
                if s and (not cells or cells[-1] != s):
                    cells.append(s)
            if cells:
                out.append(" | ".join(cells))
    text = "\n".join(out)
    if len(re.sub(r"\s", "", text)) < 80:  # 内容控件、嵌套表格等 python-docx 读不到的结构
        raw = _docx_raw(data)
        if len(raw) > len(text):
            return raw
    return text


def _textutil(data: bytes, ext: str) -> str:
    """老版 .doc、.rtf、.html 用 macOS 自带的 textutil 转文字（本机完成，不联网）。
    招聘网站导出的 .doc 很多其实是网页或 MHT 格式，先按内容识别真实格式。"""
    import os, subprocess, tempfile
    head = data[:2048].lstrip().lower()
    if head.startswith(b"mime-version") or b"content-type: multipart" in head:
        import email
        from email import policy
        msg = email.message_from_bytes(data, policy=policy.default)
        part = next((p for p in msg.walk() if p.get_content_type() == "text/html"), None)
        if part is None:
            raise ValueError("MHT 文件里没有找到正文")
        data, ext = part.get_content().encode("utf-8"), ".html"
    elif head.startswith((b"<html", b"<!doctype", b"<?xml", b"<meta", b"<head")) or b"<html" in head:
        ext = ".html"
    elif head.startswith(b"{\\rtf"):
        ext = ".rtf"
    # 没写 charset 的 UTF-8 网页（如邮件正文）textutil 会按 GBK 读成乱码，能按 UTF-8 解码就明确告诉它
    enc = []
    if ext in (".html", ".htm"):
        try:
            data.decode("utf-8")
            enc = ["-inputencoding", "UTF-8"]
        except UnicodeDecodeError:
            pass
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in" + ext)
        open(src, "wb").write(data)
        r = subprocess.run(["textutil", "-convert", "txt", "-encoding", "UTF-8", *enc, "-stdout", src],
                           capture_output=True, timeout=60)
        if r.returncode != 0:
            raise ValueError("老版 Word 文件读取失败，请另存为 .docx 或 PDF")
        return r.stdout.decode("utf-8", errors="ignore")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)  # 空字符等看不见的符号
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    text = text.replace("\u2028", "\n").replace("\u2029", "\n").replace("\r", "\n")
    # OCR 常把分隔竖线「|」认成「1」：「男 | 29岁」→「男129岁」。三位数且 1 开头的「岁」不可能是真实年龄，还原成竖线。
    text = re.sub(r"(?<![\d.])1\s*([1-9]\d)\s*(周岁|岁)", r"| \1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """返回 (文本, 方式)。失败抛 ValueError。"""
    name = filename.lower()
    ext = name[name.rfind("."):] if "." in name else ""
    if ext == ".pdf":
        text, how = _pdf(data)
    elif ext == ".docx":
        text, how = _docx(data), "docx"
    elif ext in {".doc", ".rtf", ".html", ".htm", ".mht", ".mhtml", ".wps"}:
        text, how = _textutil(data, ".doc" if ext == ".wps" else ext), "doc"
    elif ext in IMG_EXT:
        text, how = _ocr_image_bytes(data), "image-ocr"
    elif ext in {".txt", ".md"}:
        text, how = data.decode("utf-8", errors="ignore"), "text"
    else:
        raise ValueError(f"不支持的文件格式：{ext or filename}")
    text = normalize(text)
    if len(text) < 30:
        raise ValueError("没有提取到有效文字（可能是空白文件或图片太模糊）")
    return text, how
