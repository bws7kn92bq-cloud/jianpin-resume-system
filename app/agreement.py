"""一致率计算（现场对比与离线评测共用）。

主指标：成对一致率——任取两份简历，两方都能分出先后时，判断谁更靠前是否一致。随机猜为 50%。
辅助：Top-K 重叠（附随机期望）、分档完全一致率。
"""
from __future__ import annotations

from itertools import combinations

TIER_VAL = {"A": 3, "B": 2, "C": 1}


def pairwise(a: dict, b: dict) -> dict:
    """a、b：{id: 可比较的数值，越大越靠前}。只统计两方都不打平的对。"""
    ids = [i for i in a if i in b]
    agree = disagree = 0
    for x, y in combinations(ids, 2):
        da, db = a[x] - a[y], b[x] - b[y]
        if da == 0 or db == 0:
            continue
        if (da > 0) == (db > 0):
            agree += 1
        else:
            disagree += 1
    n = agree + disagree
    return {"rate": round(agree / n, 4) if n else None, "pairs": n, "agree": agree}


def topk_overlap(a_top: list, b_top: list, n_total: int) -> dict:
    k = max(len(a_top), 1)
    ov = len(set(a_top) & set(b_top))
    return {"overlap": ov, "k": len(a_top), "random_expect": round(len(a_top) * len(b_top) / max(n_total, 1), 2)}


def system_key(assessment: dict) -> float:
    """系统排序用：档位为主，档内按内部满足度。"""
    return TIER_VAL[assessment["tier"]] * 10 + assessment["score"]


def tier_agreement(a: dict, b: dict) -> float | None:
    ids = [i for i in a if i in b]
    return round(sum(a[i] == b[i] for i in ids) / len(ids), 4) if ids else None


def disagreements(sys_rank: list, hr_tier: dict, k: int = 3) -> list:
    """系统名次（百分位）与 HR 档位差距最大的简历。sys_rank：按系统排好序的 id 列表。"""
    n = len(sys_rank)
    out = []
    for pos, rid in enumerate(sys_rank):
        if rid not in hr_tier:
            continue
        sys_pct = 1 - pos / max(n - 1, 1)            # 1=最前
        hr_pct = (TIER_VAL[hr_tier[rid]] - 1) / 2     # A=1, B=0.5, C=0
        out.append({"id": rid, "gap": round(sys_pct - hr_pct, 3), "sys_pos": pos + 1, "hr_tier": hr_tier[rid]})
    out.sort(key=lambda x: -abs(x["gap"]))
    return out[:k]
