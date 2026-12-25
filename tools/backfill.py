"""给升级前上传的旧简历补原件和 HR 信息（姓名、电话、经历等）。

旧版本只存了隐去身份的文字，没有原件，界面只能显示「[姓名已隐去]」。
用法：JIANPIN_DB=<数据库> uv run python -m tools.backfill <原件所在文件夹>
按文件名匹配；只补原件和 info，不改给模型的文字（引用位置不变），不重新初筛、不扣点。
"""
from __future__ import annotations

import os
import sys

from app import db, files
from app.info import extract as extract_info
from app.parse import extract_text


def main(folder: str):
    db.init()
    found = {}
    for r, ds, fs in os.walk(folder):
        ds[:] = [d for d in ds if not d.startswith(("_", "."))]
        for f in fs:
            found.setdefault(f, os.path.join(r, f))
    with db.conn() as c:
        rows = [db.row(x) for x in c.execute("SELECT id, filename, info FROM resumes")]
    done = miss = skip = 0
    for r in rows:
        if files.orig(r["id"]):
            skip += 1
            continue
        p = found.get(r["filename"])
        if not p:
            miss += 1
            print("没找到原件：", r["filename"])
            continue
        data = open(p, "rb").read()
        files.save(r["id"], r["filename"], data)
        text, _ = extract_text(r["filename"], data)
        info = {**extract_info(text, r["filename"]), **{k: v for k, v in (r["info"] or {}).items() if v}}
        with db.conn() as c:
            c.execute("UPDATE resumes SET info=? WHERE id=?", (db.j(info), r["id"]))
        done += 1
        print(f"{r['filename']} → {info.get('name') or '（没认出姓名）'}")
    print(f"补齐 {done} 份，已有原件 {skip} 份，没找到 {miss} 份")


if __name__ == "__main__":
    main(sys.argv[1])
