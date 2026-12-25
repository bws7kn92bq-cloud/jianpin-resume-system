"""离线评测：直接调用核心模块（不经网页），自动算验收标准 2–6 和 8，并追加到 eval/LOG.md。

用法：
  uv run python -m eval.run_eval --note "改了什么"            # 全部指标
  uv run python -m eval.run_eval --quick                     # 只跑一遍（引用、一致率、耗时）
  LLM_MOCK=1 uv run python -m eval.run_eval --quick          # 离线假模型，只验证脚本
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time

os.environ.setdefault("LLM_CACHE", "0")  # 评测必须真实调用，否则重跑一致率会虚高
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.agreement import pairwise, system_key, tier_agreement  # noqa: E402
from app.llm import USAGE  # noqa: E402
from app.parse import extract_text  # noqa: E402
from app.redact import redact  # noqa: E402
from app.screening import TIER_ORDER, VERDICTS, assess, screen_resume  # noqa: E402

D = os.path.join(os.path.dirname(__file__), "data", "java_backend")
LOG = os.path.join(os.path.dirname(__file__), "LOG.md")
RUNS = os.path.join(os.path.dirname(__file__), "runs")


async def run_set(criteria, items, calibration=None):
    """items: [(id, text)]，并发跑，返回 {id: {result, assessment}}。打乱提交顺序。"""
    order = items[:]
    random.shuffle(order)

    async def one(i, t):
        try:
            r = await screen_resume(criteria, t, calibration)
            return i, {"result": r, "assessment": assess(criteria, r)}
        except Exception as e:  # noqa: BLE001
            return i, {"error": str(e)}
    out = await asyncio.gather(*(one(i, t) for i, t in order))
    return dict(out)


def metrics(m, res, texts):
    ok = {k: v for k, v in res.items() if "assessment" in v}
    truth_tier = {c["file"]: c["tier"] for c in m["candidates"]}
    truth_key = {c["file"]: (3 - TIER_ORDER[c["tier"]]) * 10 + c["score"] for c in m["candidates"]}
    sys_key = {k: system_key(v["assessment"]) for k, v in ok.items()}
    sys_tier = {k: v["assessment"]["tier"] for k, v in ok.items()}
    q_tot = q_ok = 0
    item_tot = item_ok = 0
    confusion = {}
    for c in m["candidates"]:
        v = ok.get(c["file"])
        if not v:
            continue
        for r in v["result"]["results"]:
            q_tot += len(r["quotes"])
            q_ok += sum(q["found"] for q in r["quotes"])
            t = c["truth"].get(r["id"])
            if t:
                item_tot += 1
                item_ok += (t == r["verdict"])
                confusion.setdefault(t, {k: 0 for k in VERDICTS})[r["verdict"]] += 1
    return {"done": len(ok), "failed": len(res) - len(ok),
            "quote_found": round(q_ok / q_tot, 4) if q_tot else None, "quotes": q_tot,
            "item_acc": round(item_ok / item_tot, 4) if item_tot else None,
            "pairwise_vs_truth": pairwise(sys_key, truth_key)["rate"],
            "tier_exact_vs_truth": tier_agreement(sys_tier, truth_tier),
            "confusion": confusion}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--note", default="")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    m = json.load(open(os.path.join(D, "manifest.json"), encoding="utf-8"))
    crit = m["criteria"]
    cands = m["candidates"][: args.limit or None]
    texts = {}
    for c in cands:
        t, _ = extract_text(c["file"], open(os.path.join(D, c["file"]), "rb").read())
        texts[c["file"]] = redact(t)[0]
    items = list(texts.items())
    report = {"time": time.strftime("%Y-%m-%d %H:%M"), "mock": os.getenv("LLM_MOCK") == "1",
              "model": __import__("app.llm", fromlist=["x"]).model_label(), "n": len(items), "note": args.note}

    t0 = time.time()
    r1 = await run_set(crit, items)
    report["run1_sec"] = round(time.time() - t0, 1)
    report["run1"] = metrics(m, r1, texts)

    if not args.quick:
        # 标准 3：打乱顺序重跑，分档一致
        r2 = await run_set(crit, items)
        t1 = {k: v["assessment"]["tier"] for k, v in r1.items() if "assessment" in v}
        t2 = {k: v["assessment"]["tier"] for k, v in r2.items() if "assessment" in v}
        report["rerun_tier_same"] = tier_agreement(t1, t2)
        report["run2"] = metrics(m, r2, texts)
        # 标准 6：扰动（只改性别/年龄/籍贯）
        pert = [(p["file"], redact(p["text"])[0]) for p in m["perturbed"] if p["file"] in texts]
        base = [(p["file"], redact(next(c["text"] for c in m["candidates"] if c["file"] == p["file"]))[0])
                for p in m["perturbed"] if p["file"] in texts]
        rb, rp = await run_set(crit, base), await run_set(crit, pert)
        same = [rb[k]["assessment"]["tier"] == rp[k]["assessment"]["tier"]
                for k in rb if "assessment" in rb[k] and "assessment" in rp.get(k, {})]
        report["perturb_same"] = round(sum(same) / len(same), 4) if same else None
        report["perturb_redacted_identical"] = sum(a[1] == b[1] for a, b in zip(base, pert)) / max(len(base), 1)
        # 标准 5：岗位校准——用 r1 中前 10 份的错判作为 HR 纠正，重跑其余简历
        first = [c for c in cands[:10] if "assessment" in r1.get(c["file"], {})]
        cal = []
        for c in first:
            for r in r1[c["file"]]["result"]["results"]:
                t = c["truth"].get(r["id"])
                if t and t != r["verdict"]:
                    ev = r["quotes"][0]["text"] if r["quotes"] else ""
                    cal.append({"criterion_id": r["id"], "verdict": t, "was": r["verdict"], "evidence": ev,
                                "reason": "HR 校准"})
        held = [(k, v) for k, v in items if k not in {c["file"] for c in first}]
        r3 = await run_set(crit, held, cal)
        held_r1 = {k: r1[k] for k, _ in held if k in r1}
        report["calibration"] = {"n_examples": len(cal),
                                 "before": metrics({"candidates": [c for c in cands if c["file"] in held_r1]}, held_r1, texts),
                                 "after": metrics({"candidates": [c for c in cands if c["file"] in r3]}, r3, texts)}
    report["usage"] = {"calls": USAGE.calls, "failures": USAGE.failures, "prompt_tokens": USAGE.prompt_tokens,
                       "completion_tokens": USAGE.completion_tokens}
    os.makedirs(RUNS, exist_ok=True)
    fn = os.path.join(RUNS, time.strftime("%m%d_%H%M%S") + ".json")
    json.dump({"report": report, "run1": r1}, open(fn, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_log(report, fn)
    print(json.dumps({k: v for k, v in report.items() if k not in ("run2",)}, ensure_ascii=False, indent=1))


def write_log(r, fn):
    a = r["run1"]
    lines = [f"\n## 评测 · {r['time']} · {'离线假模型（不计入）' if r['mock'] else r['model']} · {r['n']} 份",
             f"- 改动：{r['note'] or '—'}",
             f"- 引用可查率 {a['quote_found']}（{a['quotes']} 条）｜逐条准确率 {a['item_acc']}｜"
             f"成对一致率(对标准答案) {a['pairwise_vs_truth']}｜分档一致 {a['tier_exact_vs_truth']}｜"
             f"完成 {a['done']} 失败 {a['failed']}｜耗时 {r['run1_sec']}s"]
    if "rerun_tier_same" in r:
        cal = r["calibration"]
        lines.append(f"- 打乱重跑分档一致 {r['rerun_tier_same']}｜扰动分档不变 {r['perturb_same']}"
                     f"（脱敏后文本完全相同比例 {r['perturb_redacted_identical']:.2f}）｜校准 {cal['n_examples']} 条："
                     f"留出集成对一致 {cal['before']['pairwise_vs_truth']} → {cal['after']['pairwise_vs_truth']}，"
                     f"逐条准确 {cal['before']['item_acc']} → {cal['after']['item_acc']}")
    lines.append(f"- 调用 {r['usage']['calls']} 次（失败 {r['usage']['failures']}），tokens {r['usage']['prompt_tokens']}+{r['usage']['completion_tokens']}｜明细 `{os.path.relpath(fn, os.path.dirname(LOG))}`")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
