"""简历去重：把一个文件夹里的简历去重，唯一的复制到输出文件夹，并生成报告。

用法：uv run python -m tools.dedup <简历文件夹> <输出文件夹>

判定为同一个人（任一条成立）：
  1. 文件内容完全相同；
  2. 手机号相同；
  3. 邮箱相同；
  4. 正文（去掉空白和标点后）几乎相同（相似度 ≥ 0.9）。
同一人有多份时，保留文字最多的一份（通常是最新、最完整的版本）。
手机号、邮箱只在本机内存里比对，不写进报告。
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import shutil
import sys
from difflib import SequenceMatcher

from app.parse import extract_text
from app.redact import find_name

SHARED_MAX = 3  # 同一联系方式出现超过 3 份就视为公共号码
EXTS = {".pdf", ".docx", ".doc", ".rtf", ".html", ".htm", ".mht", ".png", ".jpg", ".jpeg", ".txt"}
PHONE = re.compile(r"(?<!\d)1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text).lower()


class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def main(src: str, dst: str):
    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(src) for f in fs
                   if os.path.splitext(f)[1].lower() in EXTS and not f.startswith("."))
    items, failed = [], []
    for i, path in enumerate(files, 1):
        data = open(path, "rb").read()
        try:
            text, _ = extract_text(os.path.basename(path), data)
        except Exception as e:
            text = ""
            failed.append((path, str(e)[:80]))
        items.append({"path": path, "sha": hashlib.sha256(data).hexdigest(), "text": text, "n": norm(text),
                      "phones": {re.sub(r"\D", "", m) for m in PHONE.findall(text)},
                      "emails": {m.lower() for m in EMAIL.findall(text)}, "name": find_name(text) if text else None})
        if i % 50 == 0:
            print(f"已读取 {i}/{len(files)}", flush=True)

    uf, reason = UF(len(items)), {}
    # 同一号码/邮箱出现在很多份里，多半是招聘平台或中介的联系方式，不能据此合并
    shared = set()
    for key in ("phones", "emails"):
        cnt = {}
        for it in items:
            for v in it[key]:
                cnt[v] = cnt.get(v, 0) + 1
        shared |= {v for v, n in cnt.items() if n > SHARED_MAX}

    def same_person(a, b):
        na, nb = items[a]["name"], items[b]["name"]
        return not (na and nb and na != nb)  # 两边都认出姓名且不同 → 不是同一人

    for key in ("sha", "phones", "emails"):
        seen = {}
        for i, it in enumerate(items):
            vals = it[key] if isinstance(it[key], set) else {it[key]}
            for v in vals:
                if not v or v in shared:
                    continue
                if v in seen:
                    if key == "sha" or same_person(i, seen[v]):
                        uf.union(i, seen[v])
                        reason.setdefault(i, {"sha": "文件相同", "phones": "手机号相同", "emails": "邮箱相同"}[key])
                else:
                    seen[v] = i
    # 没有联系方式的，按正文相似度比对（只比长度相近的）
    nocontact = [i for i, it in enumerate(items) if it["n"] and not ((it["phones"] | it["emails"]) - shared)]
    for a_i, a in enumerate(nocontact):
        for b in nocontact[a_i + 1:]:
            la, lb = len(items[a]["n"]), len(items[b]["n"])
            if uf.find(a) == uf.find(b) or min(la, lb) < 0.8 * max(la, lb) or not same_person(a, b):
                continue
            if SequenceMatcher(None, items[a]["n"], items[b]["n"], autojunk=False).quick_ratio() >= 0.9 and \
               SequenceMatcher(None, items[a]["n"], items[b]["n"], autojunk=False).ratio() >= 0.9:
                uf.union(a, b)
                reason.setdefault(b, "正文几乎相同")

    groups = {}
    for i in range(len(items)):
        groups.setdefault(uf.find(i), []).append(i)
    os.makedirs(dst, exist_ok=True)
    rows, kept = [], 0
    for g in groups.values():
        keep = max(g, key=lambda i: len(items[i]["n"]))
        name = os.path.basename(items[keep]["path"])
        target = os.path.join(dst, name)
        if os.path.exists(target):
            base, ext = os.path.splitext(name)
            target = os.path.join(dst, f"{base}_{keep}{ext}")
        shutil.copy2(items[keep]["path"], target)
        kept += 1
        for i in g:
            rows.append([os.path.relpath(items[i]["path"], src), "保留" if i == keep else "重复，已跳过",
                         "" if i == keep else reason.get(i, "与同组其他简历相同"),
                         os.path.basename(target), len(items[i]["n"])])
    rows.sort(key=lambda r: (r[3], r[1] != "保留"))
    report = os.path.join(dst, "_去重报告.csv")
    with open(report, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["原文件", "结果", "原因", "保留的文件", "正文字数"])
        w.writerows(rows)
    empty = sum(1 for it in items if not it["n"])
    print(f"共 {len(files)} 份 → 去重后 {kept} 份（重复 {len(files) - kept} 份）")
    print(f"读不出文字 {empty} 份（多为扫描件识别失败或格式不支持，已单独保留，请人工看一眼）")
    if failed:
        print("解析出错：", *[f"  {os.path.basename(p)}：{e}" for p, e in failed[:20]], sep="\n")
    if shared:
        print(f"有 {len(shared)} 个手机号/邮箱出现在 3 份以上简历里（可能是平台或中介的号码），没有用它们判重")
    print(f"报告：{report}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
