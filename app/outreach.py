"""初筛后的下一步：给每位候选人生成一段去招聘平台上继续聊的开场话术，给 HR 的沟通提示，以及面试时的追问清单。
只用规则拼，不调用模型、不扣点；不代发消息，由 HR 复制到招聘平台发送。
话术里的问题按这个人缺什么来问（没写明的必须条件、没写的主要工作、城市、薪资、求职意向），不再是固定三问。
性别、年龄、婚育、籍贯等一律不问。"""
from __future__ import annotations

import re

from . import kb

DEFAULT = ("{姓名}您好，我是{公司}负责招聘的{我}。看了您的简历，{亮点}，和我们在招的「{职位}」挺对口，想和您进一步聊聊。\n"
           "{问题}\n期待您的回复！")
FIELDS = ["姓名", "公司", "我", "职位", "亮点", "问题", "待确认"]

_HIGH = re.compile(r"经理|主管|总监|负责人|主任|总助|总经理助理|总裁助理|高级|资深|架构师|合伙人|副总|VP", re.I)
_LEVEL_HIGH = {"campus", "junior", "mid"}  # 这些级别的岗位，最近做到经理 / 总监的要问动机


def _clean(t: str) -> str:
    """任务原文往往很长：去掉括号说明，只留第一个分句，太长再截。"""
    t = re.sub(r"[（(][^）)]*[）)]", "", t.strip().rstrip("。；;"))
    t = re.sub(r"^(负责|参与|协助|亲手|自己|在全职工作中)", "", re.split(r"[，,；;。]", t)[0]).strip()
    if len(t) > 16:
        t = t.split("并")[0]
    if len(t) > 16:
        out = ""
        for x in t.split("、"):
            if len(out) + len(x) + 1 > 16 and out:
                break
            out = f"{out}、{x}" if out else x
        t = out[:16]
    return t


def _q(item: dict | None, n: int = 40) -> str:
    """一项判断里第一段核对过的简历原文。"""
    for q in (item or {}).get("quotes") or []:
        if isinstance(q, dict) and q.get("found") and q.get("text"):
            t = re.sub(r"\s+", " ", q["text"]).strip()
            return t if len(t) <= n else t[:n] + "…"
    return ""


def band(job: dict) -> tuple | None:
    """岗位月薪范围（千元）：先看职位信息里填的，没填就从 JD 开头一两行认。认不出返回 None。"""
    m = job.get("meta") or {}
    if m.get("salary_min") or m.get("salary_max"):
        f = lambda v: float(v) if v not in (None, "") else None
        return f(m.get("salary_min")), f(m.get("salary_max"))
    x = re.search(r"(\d+(?:\.\d+)?)\s*([千万kK])?\s*[-–—~～至]\s*(\d+(?:\.\d+)?)\s*([千万kK])", (job.get("jd") or "")[:200])
    if not x:
        return None
    k = lambda u: 10.0 if u == "万" else 1.0
    return float(x.group(1)) * k(x.group(2) or x.group(4)), float(x.group(3)) * k(x.group(4))


def city(job: dict) -> str:
    m = job.get("meta") or {}
    if m.get("city"):
        return str(m["city"]).replace("市", "")
    x = re.search(r"^\s*([\u4e00-\u9fa5]{2,4}?)市?\s*[|｜/]", (job.get("jd") or "")[:300], re.M)
    return x.group(1) if x else ""


def _bigrams(s: str) -> set:
    s = re.sub(r"[（(][^）)]*[）)]|[^\u4e00-\u9fa5A-Za-z]", "", s or "").lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _intent_off(job: dict, info: dict) -> str:
    """求职意向和职位名一个词都对不上：返回意向原文。"""
    it = (info.get("intent") or "").strip()
    if not it:
        return ""
    title = re.sub(r"[（(][^）)]*[）)]", "", job.get("title") or "")
    core = _bigrams(re.sub(r"专员|助理|工程师|经理|主管", "", title)) or _bigrams(title)
    return "" if core & _bigrams(it) else it


def _facts(job: dict, r: dict) -> dict:
    prof, res, a, info = job.get("profile") or {}, r.get("result") or {}, r.get("assessment") or {}, r.get("info") or {}
    tl = {t["id"]: t for t in res.get("tasks") or [] if isinstance(t, dict)}
    key = lambda x: -(x.get("pts") if x.get("pts") is not None else x.get("weight", 1))
    tasks = sorted(prof.get("tasks") or [], key=key)
    done = [(t, tl[t["id"]]) for t in tasks if tl.get(t["id"], {}).get("level") in ("独立负责", "做过")]
    part = [(t, tl[t["id"]]) for t in tasks if tl.get(t["id"], {}).get("level") == "协助"]
    miss = [t for t in tasks if tl.get(t["id"], {}).get("level", "无") == "无" and (t.get("weight") or 1) >= 2]
    b, jc = band(job), city(job)
    sal = info.get("salary") if isinstance(info.get("salary"), list) and info.get("salary") else None
    where = (info.get("exp_city") or info.get("city") or "").replace("市", "")
    return {"prof": prof, "res": res, "a": a, "info": info, "done": done, "part": part, "miss": miss,
            "wait": (a.get("must_unknown") or []) + (a.get("must_verify") or []),
            "band": b, "jcity": jc, "sal": sal,
            "sal_high": bool(b and b[1] and sal and sal[0] > b[1]),
            "city_off": bool(jc and where and jc not in where and where not in jc and "不限" not in where),
            "where": where, "intent_off": _intent_off(job, info),
            "high": bool((prof.get("level") or "mid") in _LEVEL_HIGH and _HIGH.search(info.get("title") or "")
                         and not _HIGH.search(job.get("title") or ""))}


def highlight(job: dict, r: dict) -> str:
    """挑 1–2 件候选人做过、岗位又最看重的事，写成一句话。没有就用通用说法。"""
    prof, res = job["profile"], r.get("result") or {}
    tl = {t["id"]: t.get("level") for t in res.get("tasks") or []}
    key = lambda x: -(x.get("pts") if x.get("pts") is not None else x.get("weight", 1))
    done = [t["text"] for t in sorted(prof.get("tasks") or [], key=key) if tl.get(t["id"]) in ("独立负责", "做过")][:2]
    if not done:
        ok = {x["id"] for x in res.get("results") or [] if x.get("verdict") == "符合"}
        done = [c["text"] for c in sorted(prof["criteria"], key=key) if c["type"] == "core" and c["id"] in ok][:2]
    return "您做过" + "、".join(f"「{_clean(t)}」" for t in done) if done else "您过往的经历"


def _wait_q(wait: list[str]) -> str:
    return "；".join(f"您是否{'具备' if not re.match(r'^(有|具备|持有|已)', w) else ''}{w}" for w in wait) + "？"


def questions(job: dict, r: dict) -> list[str]:
    """发给候选人的问题：按这个人缺什么来问，最多 5 个。"""
    f, out = _facts(job, r), ["您现在是否在看新的机会？如果合适，最快什么时候可以到岗？"]
    if f["done"]:  # 挑他做过的最重要一件事，问一句具体的，让对方知道简历是认真看过的
        t, x = f["done"][0]
        qt = _q(x, 30)
        out.append(f"看到您写了「{qt}」，能简单说说您在其中具体负责哪些部分吗？" if qt
                   else f"您之前做「{_clean(t['text'])}」时，具体负责哪些部分？")
    if f["wait"]:
        out.append(_wait_q(f["wait"]))
    if f["intent_off"]:
        out.append(f"看到您的求职意向写的是「{f['intent_off']}」，这个岗位主要做{_clean((f['prof'].get('tasks') or [{'text': job['title']}])[0]['text'])}，您也会考虑吗？")
    for t in f["miss"][:1]:
        out.append(f"这个岗位要做「{_clean(t['text'])}」，您之前的工作里接触过吗？")
    if f["city_off"]:
        out.append(f"岗位在{f['jcity']}，看您目前在{f['where']}，方便过来工作吗？")
    b = f["band"]
    if f["sal_high"]:
        out.append(f"这个岗位的月薪范围是 {b[0]:g}–{b[1]:g}k，和您的期望有些差距，想了解一下您能否接受？")
    elif not f["sal"]:
        out.append("您期望的薪资大概是多少？")
    return out[:5]


def interview(job: dict, r: dict) -> list[dict]:
    """面试追问：核实简历里写的主要工作和成果、补问没写的。每条 {q, follow, why}。"""
    f, out = _facts(job, r), []
    for t, x in f["done"][:2]:
        qt = _q(x)
        out.append({"q": (f"简历里写了「{qt}」，挑一个具体例子讲讲：当时什么情况，您本人做了哪几步，结果怎样？" if qt
                          else f"讲一个您做「{_clean(t['text'])}」的具体例子：当时什么情况，您本人做了哪几步，结果怎样？"),
                    "follow": ["这件事里哪些是您自己做的，哪些是同事或团队做的？", "遇到最难的一个问题是什么，怎么解决的？"],
                    "why": f"核实「{_clean(t['text'])}」是本人实际做过、做到什么程度"})
    for t, x in f["part"][:1]:
        out.append({"q": f"「{_clean(t['text'])}」这块，简历里看您主要是配合别人做，您自己独立负责过哪一部分？",
                    "follow": ["如果让您一个人从头做，哪一步最没把握？"],
                    "why": "简历只写了协助、参与，看能不能独立做"})
    for t in f["miss"][:2]:
        out.append({"q": f"这个岗位要做「{_clean(t['text'])}」，您以前有没有接触过？有的话讲一次经历。",
                    "follow": ["当时用什么方法或工具？", "没做过的话，打算怎么上手？"],
                    "why": "简历没写这项，可能只是没写，不等于没做过"})
    ach = (f["res"].get("achievement") or {})
    if ach.get("level") in ("可核验", "有结果") and _q(ach):
        out.append({"q": f"简历里写了「{_q(ach)}」，这个结果是怎么做出来的？",
                    "follow": ["这是您个人的数字，还是团队或公司的？", "统计的是哪段时间、按什么口径算的？", "您在里面起的作用大概占多少？"],
                    "why": "核实成果是否属实、是不是个人贡献"})
    for w in f["wait"]:
        out.append({"q": f"确认一下：{w}", "follow": ["请具体说一下时间、单位，或证书名称"],
                    "why": "必须满足的条件简历没写明，确认后在鉴聘里点「满足 / 不满足」，档位会自动更新"})
    return out


def special(job: dict, r: dict) -> list[dict]:
    """需要问清的特殊经历和注意要点：跳槽频繁、最近转了方向、资历偏高、薪资 / 城市 / 意向对不上、在读、疑似给 AI 的话。"""
    f, out = _facts(job, r), []
    prof, res, info = f["prof"], f["res"], f["info"]
    level, fam = prof.get("level") or "mid", prof.get("family") or "general"
    thr = kb.SHORT_STINT_MGR if level == "mgr" else kb.SHORT_STINT.get(fam, 12)
    short = [m for m in (res.get("tenures") or [])[:3] if isinstance(m, (int, float)) and m < thr]
    if len(short) >= 2:
        out.append({"q": "最近几段工作时间都不长，分别是什么原因离开的？",
                    "follow": ["这次为什么想换工作？", "下一份工作最看重什么？"],
                    "why": f"最近 3 段工作里有 {len(short)} 段不满 {thr} 个月"})
    if res.get("recent") in ("不同类", "没有全职") and level != "campus":
        out.append({"q": "最近一段工作和这个岗位方向不太一样，当时为什么转过去？现在为什么想回来做这类工作？",
                    "follow": ["中间断开的这段时间，原来的技能还在用吗？"],
                    "why": "最近一段全职" + ("和岗位不同类" if res["recent"] == "不同类" else "没有")})
    if f["high"]:
        out.append({"q": f"您之前做到「{info.get('title')}」，这个岗位是{kb.LEVELS.get(level, '')}的岗位，您怎么看？",
                    "follow": ["会不会很快觉得没有挑战？", "期望的薪资和职级是多少？"],
                    "why": "级别可能高于岗位，确认求职动机"})
    if f["sal_high"]:
        b = f["band"]
        out.append({"q": f"您期望 {f['sal'][0]:g}–{f['sal'][-1]:g}k，这个岗位是 {b[0]:g}–{b[1]:g}k，您能接受吗？",
                    "follow": ["最低能接受多少？"], "why": "期望薪资下限高于岗位上限（只提示，不影响分档）"})
    if f["intent_off"]:
        out.append({"q": f"您的求职意向写的是「{f['intent_off']}」，为什么也投了这个岗位？",
                    "follow": [], "why": "求职意向和岗位不一致"})
    if f["city_off"]:
        out.append({"q": f"目前在{f['where']}，到{f['jcity']}上班怎么安排？", "follow": [], "why": "所在城市和岗位城市不同"})
    if (res.get("education") or {}).get("studying"):
        out.append({"q": "目前还在读吗？什么时候毕业，能不能全职到岗？", "follow": [], "why": "简历显示在读"})
    inj = res.get("injection") or []
    if inj:
        out.append({"q": "", "follow": [], "why": f"简历里有疑似写给 AI 的话（「{inj[0].get('text', '')[:40]}」），判断时已忽略，面试时留意简历真实性"})
    return out


def tips(job: dict, r: dict) -> list[str]:
    """沟通提示（给 HR 自己看）：一行一条。"""
    a, out = r.get("assessment") or {}, []
    wait = (a.get("must_unknown") or []) + (a.get("must_verify") or [])
    if wait:
        out.append("简历没写明，务必问清：" + "、".join(wait) + "。问清后在鉴聘里点「满足 / 不满足」，档位会自动更新")
    out += [p for p in a.get("probe") or []]
    out += [h for h in a.get("hints") or []]
    for s in special(job, r):
        if s["why"] and not any(s["why"][:8] in x for x in out):
            out.append(s["why"] + (f"：{s['q']}" if s["q"] else ""))
    if not out:
        out.append("条件基本都对上了，重点确认到岗时间和期望薪资")
    return out


def render(tpl: str, job: dict, r: dict, company: str, me: str) -> str:
    a = r.get("assessment") or {}
    wait = (a.get("must_unknown") or []) + (a.get("must_verify") or [])
    name = ((r.get("info") or {}).get("name") or "").strip()
    s = tpl or DEFAULT
    qs = questions(job, r)
    v = {"姓名": name, "公司": company or "我们公司", "我": me if me and me != "HR" else "HR", "职位": job["title"],
         "亮点": highlight(job, r),
         "问题": "想先跟您确认几件事：\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(qs, 1)),
         # 用了「问题」的模板里已经包含待确认，不再重复
         "待确认": "" if "{问题}" in s or not wait else "\n另外想跟您确认一下：" + _wait_q(wait)}
    for k, x in v.items():
        s = s.replace("{" + k + "}", x)
    return re.sub(r"^您好", "您好", s.replace("您好您好", "您好")).strip()


def rows_text(items: list[dict]) -> str:
    """导出 Excel 用：把追问清单拼成一格文字。"""
    out = []
    for i, x in enumerate([x for x in items if x.get("q")], 1):
        out.append(f"{i}. {x['q']}" + "".join(f"\n   追问：{y}" for y in x.get("follow") or []) + (f"\n   （{x['why']}）" if x.get("why") else ""))
    return "\n".join(out)
