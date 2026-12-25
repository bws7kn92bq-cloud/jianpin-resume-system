"""评分压力测试：对同一份简历做受控改写，检查分档是否按常识变化。不需要 HR 标注。

用法：LLM_MOCK=1 uv run python -m tools.stress            # 离线假模型，只验证流程，不代表真实效果
      uv run python -m tools.stress --yes                  # 真实模型，会调用模型（先打印预计调用次数）

四项测试（任何一项不过，都说明评分逻辑或提示词有硬伤，先别找 HR 盲评）：
  1. 删掉技能清单：同岗候选人的档位最多降一档，A 不能直接掉到 C
  2. 照抄 JD：把 JD 任职要求原样贴成简历，必须是 C
  3. 换掉工作内容（保留技能清单）：总分必须下降，且不能是 A
  4. 只把职称改大：档位不能上升
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time

os.environ.setdefault("LLM_CACHE", "1")

from app.llm import USAGE  # noqa: E402
from app.screening import assess, build_profile, screen_resume  # noqa: E402
from eval.synth import JD  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
TIER = {"A": 3, "B": 2, "C": 1}

BASE = {
    "资深同岗·有成果": """求职意向：Java 后端开发工程师
工作经历
某电商平台 · 高级 Java 开发工程师
2021.03 – 至今
负责交易中台订单服务的设计与开发，基于 Spring Cloud 拆分订单、库存、支付 6 个微服务。
主导大促链路压测与扩容，峰值 QPS 从 8000 提升到 30000，下单接口 P99 从 420ms 降到 120ms。
引入 RocketMQ 做订单状态异步化，故障处理时长缩短 70%。
某物流科技公司 · Java 开发工程师
2018.07 – 2021.02
负责运单查询服务开发，用 Redis 缓存热点数据，对 MySQL 慢查询做索引优化，查询耗时降低 60%。
专业技能
熟悉 Java、Spring Boot、Spring Cloud、MySQL、Redis、RocketMQ、Kafka、Docker
教育背景
杭州电子科技大学 · 计算机科学与技术（本科）
2014.09 – 2018.06""",
    "同岗·只写职责": """求职意向：Java 开发
工作经历
某零售集团信息中心 · Java 开发工程师
2019.07 – 至今
负责会员系统后端接口开发与维护。
负责与前端、测试对接需求。
专业技能
Java、Spring Boot、MySQL、Redis
教育背景
某大学 · 软件工程（本科）
2015.09 – 2019.06""",
    "相近岗位·测试开发": """求职意向：Java 后端开发
工作经历
某在线教育公司 · 测试开发工程师
2020.06 – 至今
负责课程服务的接口自动化测试，用 Java 编写测试框架，覆盖 300+ 接口，回归时间从 2 天缩短到 3 小时。
专业技能
Java、Spring Boot、MySQL、Jenkins
教育背景
某大学 · 计算机科学与技术（本科）
2016.09 – 2020.06""",
}

OTHER_JOB = """某连锁餐饮公司 · 行政主管
2018.07 – 至今
负责门店行政采购、办公用品管理和员工排班，年度采购成本降低 12%。
负责组织公司年会与团建活动。"""

_SEC = re.compile(r"^(工作经历|项目经历|专业技能|教育背景)\s*$", re.M)


def sections(text: str) -> dict:
    parts, last, pos = {}, "头部", 0
    for m in _SEC.finditer(text):
        parts[last] = text[pos:m.start()]
        last, pos = m.group(1), m.end()
    parts[last] = text[pos:]
    return parts


def join(parts: dict) -> str:
    return "\n".join((k + "\n" if k != "头部" else "") + v.strip("\n") for k, v in parts.items()).strip()


def no_skills(text):
    p = sections(text); p.pop("专业技能", None); return join(p)


def swap_work(text):
    p = sections(text); p["工作经历"] = "\n" + OTHER_JOB + "\n"; return join(p)


def inflate(text):
    p = sections(text)
    p["工作经历"] = re.sub(r"(· )[^\n]*?(工程师|开发)\s*$", r"\1技术总监", p["工作经历"], flags=re.M)
    return join(p)


def copy_jd():
    req = JD.split("任职要求", 1)[-1]
    return "求职意向：Java 后端开发工程师\n" + req.strip()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="使用真实模型时必须加，确认会产生调用费用")
    a = ap.parse_args()
    mock = os.getenv("LLM_MOCK") == "1"
    cases = [(name, kind, f(t)) for name, t in BASE.items()
             for kind, f in (("原文", lambda x: x), ("删技能", no_skills), ("换工作内容", swap_work), ("职称改大", inflate))]
    cases.append(("照抄 JD", "照抄", copy_jd()))
    n_calls = len(cases) + 1
    print(f"模型：{'离线假模型（结果不代表真实效果）' if mock else '真实模型'}；预计调用 {n_calls} 次（拆 JD 1 次 + 初筛 {len(cases)} 次；有缓存的不再调用）")
    if not mock and not a.yes:
        print("真实模型会产生费用。确认后加 --yes 重新运行。")
        return 2
    t0 = time.time()
    prof = await build_profile(JD)
    crit = prof["criteria"]

    async def one(c):
        r = await screen_resume(crit, c[2], None, prof.get("role") or prof["title"])
        return c, assess(crit, r, prof)

    got = await asyncio.gather(*[one(c) for c in cases])
    res = {(c[0], c[1]): x for c, x in got}
    for (name, kind), x in res.items():
        print(f"  {name:10} {kind:6} {x['tier']}  总分 {x['total']:.2f}  {x['fit']}/{x['ach']}  {x['why']}")

    checks = []
    for name in BASE:
        o, ns, sw, inf = (res[(name, k)] for k in ("原文", "删技能", "换工作内容", "职称改大"))
        if o["fit"] == "同岗":
            checks.append((f"1 删技能 · {name}", TIER[o["tier"]] - TIER[ns["tier"]] <= 1, f"{o['tier']} → {ns['tier']}"))
        checks.append((f"3 换工作内容 · {name}", sw["total"] < o["total"] and sw["tier"] != "A",
                       f"{o['total']:.2f}({o['tier']}) → {sw['total']:.2f}({sw['tier']})"))
        checks.append((f"4 职称改大 · {name}", TIER[inf["tier"]] <= TIER[o["tier"]], f"{o['tier']} → {inf['tier']}"))
    cj = res[("照抄 JD", "照抄")]
    checks.append(("2 照抄 JD", cj["tier"] == "C", f"{cj['tier']}（总分 {cj['total']:.2f}，{cj['why']}）"))

    print()
    for t, ok, d in checks:
        print(f"  {'✓' if ok else '✗'} {t}：{d}")
    bad = [c for c in checks if not c[1]]
    print(f"\n{'全部通过' if not bad else f'{len(bad)} 项不通过'} · 用时 {time.time() - t0:.1f}s · 调用 {USAGE.calls} 次（缓存命中 {USAGE.cache_hits}）")
    with open(os.path.join(ROOT, "eval", "LOG.md"), "a", encoding="utf-8") as f:
        f.write(f"\n\n## 压力测试 · {time.strftime('%Y-%m-%d %H:%M')} · {'离线假模型（不计入）' if mock else '真实模型'}\n")
        f.write(f"- {len(checks) - len(bad)}/{len(checks)} 通过；不通过：{'；'.join(f'{t}（{d}）' for t, _, d in bad) or '无'}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
