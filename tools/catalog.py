"""简历库编目：读出每份简历（已去重），脱敏后让模型归岗位类别、估年限和学历，生成一张表。

用法：uv run python -m tools.catalog <去重后的简历文件夹> [输出csv]

- 只把脱敏后的前 1500 字发给模型；姓名、电话、性别、年龄不出本机。
- 结果写到 <文件夹>/_简历目录.csv（utf-8-sig，Excel 可直接打开），并打印各类别份数。
- 脱敏全文缓存在 <文件夹>/_text/ 下，后续评测直接复用，不用重新识别扫描件。
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import sys
from collections import Counter

from app.llm import USAGE, chat_json
from app.parse import extract_text
from app.redact import redact

EXTS = {".pdf", ".docx", ".doc", ".rtf", ".html", ".htm", ".mht", ".png", ".jpg", ".jpeg", ".webp", ".txt"}
FAMILIES = ["财务/会计/审计", "人事/行政", "销售/商务/客户", "市场/品牌/运营/新媒体", "产品", "软件开发/测试/IT",
            "电子/机械/硬件/制造工程", "设计", "法务", "供应链/采购/物流", "翻译/外语", "金融/投资", "教育/培训",
            "医药/医疗", "其他"]

SYSTEM = f"""你是招聘助理，负责给简历归类。只依据简历内容，不猜测。
family 从以下类别中选最贴近的一个：{"、".join(FAMILIES)}。
target 写求职意向或最近职位（≤12 字）；years 是相关全职工作年数（应届/实习为 0，看不出填 null）；
degree 取 大专以下/大专/本科/硕士/博士/不详；level 取 应届/初级/中级/高级/管理/不详。
如果这不是一份简历（如作品集、证书、空白），family 填「其他」，note 写原因。
只输出 JSON：{{"family": "", "target": "", "years": 0, "degree": "", "level": "", "note": ""}}"""


async def main(src: str, out: str | None):
    files = []
    for r, ds, fs in os.walk(src):
        ds[:] = [d for d in ds if not d.startswith(("_", "."))]  # 跳过 _text 缓存等
        files += [os.path.join(r, f) for f in fs
                  if os.path.splitext(f)[1].lower() in EXTS and not f.startswith(("~$", ".", "_"))]
    files.sort()
    tdir = os.path.join(src, "_text")
    os.makedirs(tdir, exist_ok=True)
    rows, sem = [], asyncio.Semaphore(int(os.environ.get("LLM_CONCURRENCY", "16")))
    out = out or os.path.join(src, "_简历目录.csv")
    done = {}  # 续跑：上次已成功归类的不再调用模型
    if os.path.exists(out):
        done = {r["文件"]: r for r in csv.DictReader(open(out, encoding="utf-8-sig"))
                if r["类别"] not in ("判断失败", "读取失败", "")}
    rows.extend(done.values())
    files = [p for p in files if os.path.relpath(p, src) not in done]

    async def one(path):
        name = os.path.relpath(path, src)
        row = {"文件": name, "类别": "", "求职意向": "", "年限": "", "学历": "", "级别": "", "字数": 0, "读取方式": "", "备注": ""}
        cache = os.path.join(tdir, hashlib.md5(name.encode()).hexdigest() + ".txt")
        try:
            if os.path.exists(cache):
                text, how = open(cache, encoding="utf-8").read(), "缓存"
            else:
                raw, how = await asyncio.to_thread(extract_text, os.path.basename(path), open(path, "rb").read())
                text = redact(raw)[0]
                open(cache, "w", encoding="utf-8").write(text)
            row.update({"字数": len(text), "读取方式": how})
        except Exception as e:  # noqa: BLE001
            row.update({"类别": "读取失败", "备注": str(e)[:60]})
            rows.append(row)
            return
        try:
            async with sem:
                r = await chat_json(SYSTEM, text[:1500], max_tokens=2000, tag="catalog")
            if isinstance(r, list):  # 模型偶尔把对象包在数组里
                r = r[0] if r and isinstance(r[0], dict) else {}
            fam = r.get("family", "其他")
            row.update({"类别": fam if fam in FAMILIES else "其他", "求职意向": r.get("target", ""),
                        "年限": "" if r.get("years") is None else r.get("years"), "学历": r.get("degree", ""),
                        "级别": r.get("level", ""), "备注": r.get("note", "")})
        except Exception as e:  # noqa: BLE001
            row.update({"类别": "判断失败", "备注": str(e)[:60]})
        rows.append(row)
        if len(rows) % 50 == 0:
            print(f"  {len(rows)}/{len(files)}", flush=True)

    await asyncio.gather(*[one(p) for p in files])
    rows.sort(key=lambda x: (x["类别"], x["文件"]))
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    c = Counter(r["类别"] for r in rows)
    print(f"共 {len(rows)} 份 → {out}")
    for k, v in c.most_common():
        lv = Counter(r["级别"] for r in rows if r["类别"] == k)
        print(f"  {k}：{v}  （{dict(lv.most_common(4))}）")
    print(f"调用 {USAGE.calls} 次，输入 {USAGE.prompt_tokens} / 输出 {USAGE.completion_tokens} tokens")
    json.dump(dict(c), open(os.path.join(src, "_类别统计.json"), "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
