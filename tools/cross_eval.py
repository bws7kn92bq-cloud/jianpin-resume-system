"""跨岗位区分测试：用一份 JD 去比「本岗位类别」和「其他类别」的真实简历，看本类是否排在前面。
不需要 HR 分档——标准答案来自简历自身的岗位类别（tools.catalog 按求职意向/经历归类）。

用法：uv run python -m tools.cross_eval --jd JD.txt --family 人事/行政 [--strict 人事|HR|招聘|人力]
       [--lib data/real/简历库_去重] [--n 40] [--seed 1]

- 本类抽 n 份、其他类别合计抽 n 份（各类按比例），排除混在库里的 20 份虚拟简历和非简历。
- 直接用 catalog 缓存的脱敏文字，不重新识别扫描件；LLM_CACHE=1，重跑不再花钱。
- 指标：
  区分度  = 随机取一份本类、一份他类，本类排得更靠前的概率（0.5 = 瞎猜，1.0 = 完全分开）
  严格区分度 = 只把求职意向命中 --strict 的算本类（如人事/行政里只算做人事的，不算行政）
  各组 A/B/C 档分布、本类误判为 C 的、他类混进 A 的明细
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import random
import re
import time
from collections import Counter

os.environ.setdefault("LLM_CACHE", "1")

from app.llm import USAGE  # noqa: E402
from app.screening import assess, build_profile, screen_resume  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
VIRTUAL = os.path.join(ROOT, "..", "真实简历库", "20_virtual_resumes")
TIER_VAL = {"A": 3, "B": 2, "C": 1}


def auc(pos: list[float], neg: list[float]) -> float:
    if not pos or not neg:
        return float("nan")
    s = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return s / (len(pos) * len(neg))


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jd", required=True)
    ap.add_argument("--family", required=True)
    ap.add_argument("--strict", default="")
    ap.add_argument("--lib", default=os.path.join(ROOT, "data", "real", "简历库_去重"))
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    name = os.path.splitext(os.path.basename(a.jd))[0]
    out_dir = os.path.join(ROOT, "data", "real", "cross", name)
    os.makedirs(out_dir, exist_ok=True)

    virtual = set(os.listdir(VIRTUAL)) if os.path.isdir(VIRTUAL) else set()
    rows = [r for r in csv.DictReader(open(os.path.join(a.lib, "_简历目录.csv"), encoding="utf-8-sig"))
            if r["类别"] not in ("其他", "读取失败", "判断失败", "")
            and os.path.basename(r["文件"]) not in virtual and int(r["字数"] or 0) >= 200]
    rng = random.Random(a.seed)
    pos_pool = [r for r in rows if r["类别"] == a.family]
    neg_pool = [r for r in rows if r["类别"] != a.family]
    pos = rng.sample(pos_pool, min(a.n, len(pos_pool)))
    neg = rng.sample(neg_pool, min(a.n, len(neg_pool)))
    sample = pos + neg
    print(f"本类「{a.family}」{len(pos)} 份（库里共 {len(pos_pool)}），其他类别 {len(neg)} 份："
          f"{dict(Counter(r['类别'] for r in neg).most_common())}")

    prof_path = os.path.join(out_dir, "profile.json")
    if os.path.exists(prof_path):
        prof = json.load(open(prof_path, encoding="utf-8"))
    else:
        prof = await build_profile(open(a.jd, encoding="utf-8").read().strip())
        json.dump(prof, open(prof_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    crit = prof["criteria"]
    print(f"条件 {len(crit)} 条：" + "；".join(f"[{c['type']}]{c['text']}" for c in crit))
    print(f"已忽略：{prof.get('ignored')}")

    res, fail, t0 = {}, {}, time.time()

    async def one(r):
        k = r["文件"]
        text = open(os.path.join(a.lib, "_text", hashlib.md5(k.encode()).hexdigest() + ".txt"), encoding="utf-8").read()
        try:
            s = await screen_resume(crit, text)
            res[k] = {"row": r, "result": s, "assessment": assess(crit, s)}
        except Exception as e:  # noqa: BLE001
            fail[k] = str(e)[:100]

    await asyncio.gather(*[one(r) for r in sample])
    sec = time.time() - t0

    def val(k):
        x = res[k]["assessment"]
        return TIER_VAL[x["tier"]] + x["score"] / 10

    pk = [r["文件"] for r in pos if r["文件"] in res]
    nk = [r["文件"] for r in neg if r["文件"] in res]
    strict_re = re.compile(a.strict) if a.strict else None
    sp = [k for k in pk if strict_re and strict_re.search(res[k]["row"]["求职意向"])]
    so = [k for k in pk + nk if k not in sp]
    tiers = lambda ks: dict(Counter(res[k]["assessment"]["tier"] for k in ks))  # noqa: E731
    quotes = [q for v in res.values() for r in v["result"]["results"] for q in r["quotes"]]

    lines = [f"## 跨岗位区分 · {name} · {time.strftime('%Y-%m-%d %H:%M')}",
             f"- 本类「{a.family}」{len(pk)} 份，档位 {tiers(pk)}；其他类别 {len(nk)} 份，档位 {tiers(nk)}",
             f"- **区分度 {auc([val(k) for k in pk], [val(k) for k in nk]):.3f}**（0.5=瞎猜）"]
    if strict_re:
        lines.append(f"- 严格区分度（求职意向命中「{a.strict}」的 {len(sp)} 份 vs 其余 {len(so)} 份）："
                     f"{auc([val(k) for k in sp], [val(k) for k in so]):.3f}；严格本类档位 {tiers(sp)}")
    lines += [f"- 引用可查率 {sum(q['found'] for q in quotes) / max(1, len(quotes)):.3f}（{len(quotes)} 条）",
              f"- 用时 {sec:.0f} 秒，失败 {len(fail)} 份，调用 {USAGE.calls} 次，"
              f"tokens 入 {USAGE.prompt_tokens} / 出 {USAGE.completion_tokens}",
              f"- 已忽略的歧视性要求：{prof.get('ignored')}"]
    lines.append("- 他类却进了 A 档：" + ("；".join(
        f"{res[k]['row']['类别']}/{res[k]['row']['求职意向']}" for k in nk if res[k]["assessment"]["tier"] == "A") or "无"))
    lines.append("- 本类判为 C 档（前 8）：" + ("；".join(
        f"{res[k]['row']['求职意向']}({res[k]['row']['级别']})" for k in pk if res[k]["assessment"]["tier"] == "C")[:8] or "无"))
    report = "\n".join(lines)
    print(report)

    detail = [{"文件": k, "类别": v["row"]["类别"], "求职意向": v["row"]["求职意向"], "级别": v["row"]["级别"],
               "本类": k in pk, "档位": v["assessment"]["tier"], "满足度": v["assessment"]["score"],
               "摘要": v["result"]["summary"]} for k, v in res.items()]
    detail.sort(key=lambda d: -val(d["文件"]))
    with open(os.path.join(out_dir, "明细.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail[0]))
        w.writeheader()
        w.writerows(detail)
    json.dump(res, open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8"), ensure_ascii=False)
    with open(os.path.join(ROOT, "eval", "LOG.md"), "a", encoding="utf-8") as f:
        f.write("\n\n" + report + "\n")


if __name__ == "__main__":
    asyncio.run(main())
