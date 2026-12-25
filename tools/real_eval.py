"""真实数据评测：拿 HR 的分档当标准答案，算系统和 HR 的一致率。

用法：
  uv run python -m tools.real_eval --jd JD.txt --resumes 简历文件夹 --labels HR分档.xlsx [--labels2 第二位HR.xlsx]
        [--name 岗位名] [--note "改了什么"] [--final]

HR 分档表：Excel 或 CSV，表头里有「文件」和「档」字样的两列即可（如「文件名」「档位」），档位填 A/B/C。
文件名可以带或不带扩展名。

- 首次运行会用 JD 拆条件，存到 data/real/<岗位名>/profile.json；之后一直复用这份条件
  （要改条件就直接改这个文件，或删掉让它重新拆）。
- 有 HR 分档的简历固定分成两份：调整集（约 2/3）和留出集（约 1/3）。平时只报调整集；
  --final 才报留出集。留出集只在最后看一次，否则数字会虚高。
- 模型结果走缓存：条件和提示词不变时重跑不花钱；改了才重新调用。
- 所有明细（含简历文件名）只写在 data/real/ 下（不进 git）；LOG.md 只记指标。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter

os.environ.setdefault("LLM_CACHE", "1")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.agreement import TIER_VAL, pairwise, system_key, tier_agreement, topk_overlap  # noqa: E402
from app.llm import USAGE, model_label  # noqa: E402
from app.parse import extract_text  # noqa: E402
from app.redact import redact  # noqa: E402
from app.screening import assess, build_profile, rank, screen_resume  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
LOG = os.path.join(ROOT, "eval", "LOG.md")
EXTS = {".pdf", ".docx", ".doc", ".rtf", ".html", ".htm", ".mht", ".png", ".jpg", ".jpeg", ".webp", ".txt"}


def key(name: str) -> str:
    """文件名比对用：去扩展名、全半角统一、去空白，大小写不敏感。"""
    base = os.path.basename(str(name)).strip()
    stem, ext = os.path.splitext(base)
    if ext.lower() in EXTS:
        base = stem
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", base)).lower()


def read_labels(path: str) -> dict:
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
        rows = [[("" if v is None else str(v)) for v in r] for r in ws.iter_rows(values_only=True)]
    else:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    head = rows[0]
    fi = next((i for i, h in enumerate(head) if "文件" in h or "简历" in h or "name" in h.lower()), None)
    ti = next((i for i, h in enumerate(head) if "档" in h or "tier" in h.lower() or "等级" in h), None)
    if fi is None or ti is None:
        sys.exit(f"{path}：表头里没找到「文件名」和「档位」两列，现在的表头是 {head}")
    out, bad = {}, []
    for r in rows[1:]:
        if len(r) <= max(fi, ti) or not r[fi].strip():
            continue
        t = unicodedata.normalize("NFKC", r[ti]).strip().upper()[:1]
        if t in TIER_VAL:
            out[key(r[fi])] = t
        else:
            bad.append(r[fi])
    if bad:
        print(f"  {os.path.basename(path)}：{len(bad)} 行档位不是 A/B/C，已跳过（如 {bad[:3]}）")
    return out


def split(k: str) -> str:
    """按文件名哈希固定分组，每次运行结果一样；约 1/3 进留出集。"""
    return "holdout" if int(hashlib.md5(k.encode()).hexdigest(), 16) % 3 == 0 else "dev"


def metrics(ids, sys_res, hr):
    ids = [i for i in ids if i in sys_res and i in hr]
    if not ids:
        return None
    ordered = [i for i in (c["_k"] for c in rank([{"_k": i, **sys_res[i]} for i in ids]))]
    sk = {i: system_key(sys_res[i]["assessment"]) for i in ids}
    st = {i: sys_res[i]["assessment"]["tier"] for i in ids}
    hv = {i: TIER_VAL[hr[i]] for i in ids}
    conf = Counter((hr[i], st[i]) for i in ids)
    hr_a = [i for i in ids if hr[i] == "A"]
    return {"n": len(ids), "pairwise": pairwise(sk, hv), "tier_exact": tier_agreement(st, {i: hr[i] for i in ids}),
            "hr_dist": dict(Counter(hr[i] for i in ids)), "sys_dist": dict(Counter(st.values())),
            "confusion": {f"HR{a}→系统{b}": conf[(a, b)] for a in "ABC" for b in "ABC" if conf[(a, b)]},
            "topA": topk_overlap(ordered[:len(hr_a)], hr_a, len(ids)) if hr_a else None,
            "far_off": [i for i in ids if abs(TIER_VAL[hr[i]] - TIER_VAL[st[i]]) == 2]}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jd", required=True)
    ap.add_argument("--resumes", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--labels2")
    ap.add_argument("--name")
    ap.add_argument("--note", default="")
    ap.add_argument("--final", action="store_true", help="同时报告留出集（只在最后用）")
    ap.add_argument("--all", action="store_true", help="没有 HR 分档的简历也一起跑（测稳定性、速度、费用）")
    a = ap.parse_args()

    name = a.name or os.path.splitext(os.path.basename(a.jd))[0]
    out_dir = os.path.join(ROOT, "data", "real", re.sub(r"[\\/:*?\"<>|\s]+", "_", name))
    os.makedirs(out_dir, exist_ok=True)
    jd = open(a.jd, encoding="utf-8").read().strip()

    prof_path = os.path.join(out_dir, "profile.json")
    if os.path.exists(prof_path):
        prof = json.load(open(prof_path, encoding="utf-8"))
        print(f"复用已有条件：{prof_path}")
    else:
        prof = await build_profile(jd)
        json.dump(prof, open(prof_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"已从 JD 拆出 {len(prof['criteria'])} 条条件，存到 {prof_path}（可直接编辑后重跑）")
    crit = prof["criteria"]

    hr = read_labels(a.labels)
    hr2 = read_labels(a.labels2) if a.labels2 else {}
    files = {key(f): os.path.join(r, f) for r, _, fs in os.walk(a.resumes) for f in fs
             if os.path.splitext(f)[1].lower() in EXTS and not f.startswith(("~$", "."))}
    missing = [k for k in hr if k not in files]
    if missing:
        print(f"HR 表里有 {len(missing)} 个文件名在文件夹里找不到（如 {missing[:5]}），已跳过")
    todo = sorted(files) if a.all else sorted(k for k in files if k in hr or k in hr2)
    print(f"简历文件 {len(files)} 份，有 HR 分档 {len(hr) - len(missing)} 份，本次判断 {len(todo)} 份")

    texts, parse_fail = {}, {}
    for k in todo:
        try:
            t, _ = extract_text(os.path.basename(files[k]), open(files[k], "rb").read())
            texts[k] = redact(t)[0]
        except Exception as e:  # noqa: BLE001
            parse_fail[k] = str(e)[:100]

    t0, done = time.time(), 0
    sys_res, fail = {}, {}

    async def one(k):
        nonlocal done
        try:
            r = await screen_resume(crit, texts[k], prof.get("calibration"))
            sys_res[k] = {"result": r, "assessment": assess(crit, r)}
        except Exception as e:  # noqa: BLE001
            fail[k] = str(e)[:200]
        done += 1
        if done % 20 == 0:
            print(f"  已判断 {done}/{len(texts)}（{time.time() - t0:.0f}s）", flush=True)

    await asyncio.gather(*[one(k) for k in texts])
    sec = round(time.time() - t0, 1)

    q_all = [q for v in sys_res.values() for x in v["result"]["results"] for q in x["quotes"]]
    groups = {g: [k for k in hr if split(k) == g] for g in ("dev", "holdout")}
    rep = {"time": time.strftime("%Y-%m-%d %H:%M"), "model": model_label(), "note": a.note, "name": name,
           "n_screened": len(sys_res), "parse_fail": parse_fail, "screen_fail": fail, "sec": sec,
           "quote_found": round(sum(q["found"] for q in q_all) / len(q_all), 4) if q_all else None,
           "dev": metrics(groups["dev"], sys_res, hr),
           "holdout": metrics(groups["holdout"], sys_res, hr) if a.final else "（未开封，加 --final 才看）",
           "usage": {"calls": USAGE.calls, "failures": USAGE.failures, "cache_hits": USAGE.cache_hits,
                     "prompt_tokens": USAGE.prompt_tokens, "completion_tokens": USAGE.completion_tokens}}
    if hr2:
        both = [k for k in hr if k in hr2]
        rep["hr_vs_hr"] = {"n": len(both), "pairwise": pairwise({k: TIER_VAL[hr[k]] for k in both},
                                                                {k: TIER_VAL[hr2[k]] for k in both}),
                           "tier_exact": tier_agreement({k: hr[k] for k in both}, {k: hr2[k] for k in both})}
        rep["sys_vs_hr2"] = metrics(both, sys_res, hr2)

    # 分歧明细：调整集里系统和 HR 差两档的，逐条列出系统判断，供人工查原因
    stamp = time.strftime("%m%d_%H%M%S")
    with open(os.path.join(out_dir, f"分歧_{stamp}.md"), "w", encoding="utf-8") as f:
        f.write(f"# 调整集分歧明细 · {rep['time']}\n\n")
        names = {c["id"]: c["text"] for c in crit}
        dev = [k for k in groups["dev"] if k in sys_res]
        dev.sort(key=lambda k: -abs(TIER_VAL[hr[k]] - TIER_VAL[sys_res[k]["assessment"]["tier"]]))
        for k in dev:
            s = sys_res[k]
            if s["assessment"]["tier"] == hr[k]:
                continue
            f.write(f"## {os.path.basename(files[k])}　HR {hr[k]} / 系统 {s['assessment']['tier']}\n")
            f.write(f"{s['result'].get('summary', '')}\n\n")
            for x in s["result"]["results"]:
                f.write(f"- {names.get(x['id'], x['id'])}：**{x['verdict']}**　{x.get('reason', '')}\n")
            f.write("\n")
    json.dump({"report": rep, "results": {os.path.basename(files[k]): v for k, v in sys_res.items()}},
              open(os.path.join(out_dir, f"run_{stamp}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def line(tag, m):
        if not isinstance(m, dict):
            return f"- {tag}：{m}"
        return (f"- {tag} {m['n']} 份：成对一致 {m['pairwise']['rate']}｜分档一致 {m['tier_exact']}｜"
                f"差两档 {len(m['far_off'])} 份｜HR 分布 {m['hr_dist']} 系统分布 {m['sys_dist']}｜"
                f"A 档重合 {m['topA']['overlap'] if m['topA'] else '—'}/{m['topA']['k'] if m['topA'] else '—'}")

    lines = [f"\n## 真实数据 · {rep['time']} · {rep['model']} · {name}",
             f"- 改动：{a.note or '—'}",
             f"- 判断 {len(sys_res)} 份（解析失败 {len(parse_fail)}，判断失败 {len(fail)}），耗时 {sec}s，"
             f"引用可查率 {rep['quote_found']}，调用 {USAGE.calls} 次（缓存命中 {USAGE.cache_hits}）",
             line("调整集", rep["dev"]), line("留出集", rep["holdout"])]
    if hr2:
        h = rep["hr_vs_hr"]
        lines.append(f"- HR 对 HR {h['n']} 份：成对一致 {h['pairwise']['rate']}｜分档一致 {h['tier_exact']}")
        lines.append(line("系统对第二位 HR", rep["sys_vs_hr2"]))
    lines.append(f"- 明细（不进 git）：data/real/{os.path.basename(out_dir)}/run_{stamp}.json")
    open(LOG, "a", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    if isinstance(rep["dev"], dict):
        print("混淆矩阵（调整集）：", rep["dev"]["confusion"])


if __name__ == "__main__":
    asyncio.run(main())
