"""离线假模型（LLM_MOCK=1）：只用于在没有模型额度时测试流程是否跑通，结果不代表系统准确率。"""
from __future__ import annotations

import re

KW = [
    (r"学历|本科|专业", r"本科|硕士|大专"),
    (r"Java", r"Java 开发工程师|Java"),
    (r"Spring", r"Spring"),
    (r"MySQL|Redis|SQL", r"索引|缓存|分库|MySQL|Redis"),
    (r"高并发|大流量", r"QPS|日订单|日均|大促"),
    (r"消息队列|Kafka|MQ", r"RocketMQ|Kafka|RabbitMQ"),
    (r"电商|零售", r"电商|零售"),
    (r"带团队|负责人", r"负责人|带领|组长|指导"),
    (r"Docker|Kubernetes|云原生", r"Docker|Kubernetes"),
]


def _jd(user: str) -> dict:
    from eval.synth import CRITERIA  # 演示 JD 用固定画像
    crit = [{**{k: c[k] for k in ("text", "type", "rubric")},
             "weight": (3 if c["weight"] >= 4 else 2 if c["weight"] == 3 else 1) if c["type"] == "core" else 1}
            for c in CRITERIA]
    return {"title": "Java 后端开发工程师（电商交易方向）", "family": "tech", "level": "mid", "industry": "",
            "tasks": [{"text": "Java 后端服务设计与开发", "weight": 3}, {"text": "MySQL / Redis 数据与缓存设计", "weight": 2},
                      {"text": "高并发场景性能优化", "weight": 2}, {"text": "带领或指导开发小组", "weight": 1}],
            "role": "负责 Java 后端服务设计与开发的研发岗位", "criteria": crit,
            "ignored": ["男性优先", "年龄 35 岁以下"], "questions": ["实习经历是否计入工作年限？"]}


def _screen(user: str) -> dict:
    crit = re.findall(r"^\[(c\d+)\]（[^）]*）(.+)$", user, re.M)
    resume = user.split("<<<", 1)[1].rsplit(">>>", 1)[0]
    lines = [l.strip() for l in resume.splitlines() if l.strip()]
    results = []
    for cid, text in crit:
        pat = next((p for k, p in KW if re.search(k, text)), None)
        hit = [l for l in lines if pat and re.search(pat, l)]
        if not hit:
            results.append({"id": cid, "verdict": "未提及", "quotes": [], "reason": "简历未写相关内容"})
            continue
        strong = [l for l in hit if re.search(r"\d", l) and not re.search(r"了解|熟悉", l)]
        v = "符合" if strong else "部分符合"
        q = (strong or hit)[0][:60]
        results.append({"id": cid, "verdict": v, "quotes": [q], "reason": "（离线假模型）关键词匹配"})
    out = {"results": results, "summary": "（离线假模型输出，仅用于测试流程）"}
    m = re.search(r"## 同岗定义\n(.+)", user)
    tasks = re.findall(r"^\[(t\d+)\] (.+?)（", user, re.M)
    if tasks:
        exp = _exp_lines(lines)
        out["tasks"] = []
        for tid, text in tasks:
            f = _fit(text, exp)
            lv = {"同岗": "独立负责", "相近": "做过"}.get(f["level"], "无")
            out["tasks"].append({"id": tid, "level": lv, "intern_level": "无", "quotes": f["quotes"], "reason": "（离线假模型）"})
        out["achievement"] = _ach(exp)
        deg = next((d for d in ("博士", "硕士", "本科", "大专") if any(d in l for l in lines)), "未写")
        out["education"] = {"degree": deg, "studying": False, "major": "", "major_fit": "未写"}
        out["tenures"], out["years"] = [], 3 if exp else 0
        out["intern_months"], out["recent"] = 0, "同类" if exp else "没有全职"
        out["industry"] = {"level": "未写", "reason": ""}
    elif m:
        exp = _exp_lines(lines)
        out["fit"], out["achievement"] = _fit(m.group(1), exp), _ach(exp)
        for r in out["results"]:  # 只在技能清单里出现、经历里没有的，最多「部分符合」
            if r["verdict"] == "符合" and r["quotes"] and not any(r["quotes"][0] in l for l in exp):
                r["verdict"] = "部分符合"
    return out


_HEAD = re.compile(r"^(工作|项目|实习)(经历|经验)\s*$")
_OTHER = re.compile(r"^(教育(背景|经历)|专业技能|技能(清单|特长)?|自我评价|个人(简介|优势)|证书|荣誉|求职意向)\s*$")


def _exp_lines(lines: list[str]) -> list[str]:
    """工作 / 项目经历段落里的行；没有这类段落标题的（如照抄 JD）视为没有经历。"""
    out, inside = [], False
    for l in lines:
        if _HEAD.match(l):
            inside = True
        elif _OTHER.match(l):
            inside = False
        elif inside:
            out.append(l)
    return out


def _fit(role: str, lines: list[str]) -> dict:
    """看同岗定义里的词在简历中出现了多少（离线近似，不代表真实判断）。"""
    words = set(re.findall(r"[A-Za-z]{3,}", role))
    cjk = re.sub(r"[^\u4e00-\u9fff]", "", re.sub(r"负责|岗位|相关|工作|企业|设计|与|的|和", "", role))
    words |= {cjk[i:i + 2] for i in range(len(cjk) - 1)}
    hit = [l for l in lines if any(w in l for w in words)]
    kinds = {w for w in words if any(w in l for l in lines)}
    level = "同岗" if len(kinds) >= 3 and len(hit) >= 3 else "相近" if hit else "转行"
    return {"level": level, "years": 3 if level == "同岗" else 0, "quotes": [hit[0][:60]] if hit else [],
            "reason": "（离线假模型）同岗定义关键词匹配"}


def _ach(lines: list[str]) -> dict:
    for level, pat in (("可核验", r"\d.*(%|倍|提升|降低|增长|缩短|节省)|(提升|降低|增长|缩短).*\d"),
                       ("有结果", r"上线|完成|实现|落地"), ("有动作", r"主导|搭建|设计|优化|推动")):
        hit = [l for l in lines if re.search(pat, l)]
        if hit:
            return {"level": level, "quotes": [hit[0][:60]], "reason": "（离线假模型）"}
    return {"level": "无", "quotes": [], "reason": "（离线假模型）"}


def respond(system: str, user: str) -> dict:
    if "拆成可以逐条对照" in system:
        return _jd(user)
    return _screen(user)
