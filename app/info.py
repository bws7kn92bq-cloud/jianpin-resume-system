"""从简历原文里用规则提取 HR 要看的信息：姓名、性别、年龄、年限、电话、邮箱、最近公司、学历。

只给 HR 看，不发给模型、不参与判断。宁缺勿错：拿不准就留空。
"""
from __future__ import annotations

import re
import time

from .redact import find_name

DATE = r"(?:19|20)\d{2}\s*[./\-年]\s*\d{1,2}\s*月?"
RANGE = re.compile(rf"({DATE})\s*[-–—~～至到]+\s*({DATE}|至今|现在|今)")
NOT_COMPANY = re.compile(r"^(?:负责|开展|参与|协助|主导|完成|对接|管理|处理|通过|为|与|和|及|在|从|向|对|使|帮助|担任|所在|该|本|各|多家|总|分|子)"
                         r"|^(?:维护|竞对|预测|整合|编制|上市|任职|投资|根据|基于|依托|针对|国有|食品|按照|配合|支持|推动|组织|建立|优化|制定|提升|实现|客户|合作|外资|民营|母)"
                         r"|^定期|[对为向给替帮]公司$|(?:负责|开展|参与|协助|以及|和公司|及公司|总公司$|分公司$|子公司$|的公司|去中心)|^(?:有限|股份|集团|公司|中心|银行|酒店|医院|有限公司|股份有限公司|有限责任公司)$")
DEGREES = [("博士", "博士"), ("硕士", "硕士"), ("研究生", "硕士"), ("MBA", "硕士"), ("本科", "本科"), ("学士", "本科"), ("大专", "大专"),
           ("专科", "大专"), ("中专", "中专"), ("高中", "高中")]
SCHOOL = re.compile(r"([\u4e00-\u9fa5]{2,14}?(?:大学[\u4e00-\u9fa5]{0,8}学院|大学|学院|专科学校|职业学校|技术学校))(?![\u4e00-\u9fa5]{0,2}(?:生|英语))")
COMPANY = re.compile(r"([\u4e00-\u9fa5A-Za-z0-9（）()&·]{2,28}?(?:有限责任公司|股份有限公司|有限公司|公司|集团|银行|事务所|医院|研究院|研究所|工作室|中心|酒店))")
TITLE = re.compile(r"([\u4e00-\u9fa5A-Za-z/（）()+]{0,14}(?:工程师|经理|专员|主管|总监|会计|出纳|助理|设计师|顾问|策划|运营|销售|客服|教师|老师|讲师|"
                   r"研究员|分析师|架构师|实习生|主任|秘书|文员|翻译|律师|编辑|店长|采购|HRBP|BP|总经理|负责人|专家|组长|前台|化妆师|技术员))")
WORK_HEAD = re.compile(r"(工作经[历验]|工作履历|职业经历|任职经历|实习经[历验])")
EDU_HEAD = re.compile(r"(教育背景|教育经历|学习经历|毕业院校)")
OTHER_HEAD = re.compile(r"(项目经[历验]|自我评价|个人优势|技能|证书|荣誉|校园经历|在校经历)")


def _ym(s: str) -> str:
    m = re.match(r"((?:19|20)\d{2})\s*[./\-年]\s*(\d{1,2})", s)
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else "至今"


def _section(text: str, head: re.Pattern) -> str:
    """从某个标题行到下一个别的标题行。"""
    out, on = [], False
    heads = [WORK_HEAD, EDU_HEAD, OTHER_HEAD]
    for line in text.splitlines():
        s = line.strip()
        if len(s) <= 14:
            hit = next((h for h in heads if h.search(s) and not RANGE.search(s)), None)
            if hit:
                on = hit is head
                continue
        if on:
            out.append(s)
    return "\n".join(out)


def _name(text: str, filename: str) -> str:
    return find_name(text, filename) or ""


def _gender(head: str) -> str:
    m = re.search(r"性\s*别\s*[:：]?\s*(男|女)", head) or \
        re.search(r"(?<![\u4e00-\u9fa5])(男|女)(?=\s*(?:[|｜/／,，·]|$|\s+\d{2}))", head, re.M)
    return m.group(1) if m else ""


def _age(text: str, head: str) -> int | None:
    m = re.search(r"年\s*龄\s*[:：]?\s*(\d{2})", head) or re.search(r"(?<![\d.])(\d{2})\s*周?岁", head)
    if m:
        a = int(m.group(1))
        return a if 15 <= a <= 70 else None
    m = re.search(r"(?:出生\w{0,2}|生\s*日)\s*[:：]?\s*((?:19|20)\d{2})\s*[./\-年]?\s*(\d{1,2})?", text)
    if m:
        t = time.localtime()
        a = t.tm_year - int(m.group(1)) - (1 if m.group(2) and int(m.group(2)) > t.tm_mon else 0)
        return a if 15 <= a <= 70 else None
    return None


def _years(text: str) -> int | None:
    m = re.search(r"(?:工作年限|工作经验|工作时长|从业年限|开发经验)\s*[:：]\s*(\d{1,2})\s*\+?\s*年", text) or \
        re.search(r"(?<![\d.])(\d{1,2})\s*\+?\s*年(?:以上|多)?[\u4e00-\u9fa5A-Za-z /]{0,14}?(?:经验|工作经历)", text[:1500])
    y = int(m.group(1)) if m else None
    return y if y is not None and 0 < y <= 45 else None


def _edu(text: str) -> dict:
    sec = _section(text, EDU_HEAD)
    src = sec or text[:3000]
    best = {}
    for name, norm in DEGREES:
        if name in src:
            best["degree"] = norm
            break
    lines = src.splitlines()
    for i, l in enumerate(lines):
        m = SCHOOL.search(l)
        if not m or (not sec and not (RANGE.search(" ".join(lines[max(0, i - 1):i + 2])) or re.search("本科|硕士|大专|博士|学历|专业", l))):
            continue
        school = re.sub(r"^(?:毕业于|就读于|毕业院校|学校|院校)", "", m.group(1))
        best["school"] = school
        near = " ".join(lines[max(0, i - 1):i + 3])
        r = RANGE.search(near)
        if r:
            best["edu_time"] = f"{_ym(r.group(1))} 至 {_ym(r.group(2))}"
        mm = re.search(r"专\s*业\s*[:：]\s*([\u4e00-\u9fa5]{2,14})", near)
        if mm:
            best["major"] = mm.group(1)
        else:
            rest = l[m.end():] + " " + (lines[i + 1] if i + 1 < len(lines) else "")
            for tok in re.split(r"[\s|｜/／,，·()（）\-–—:：]+", RANGE.sub(" ", rest)):
                if re.fullmatch(r"[\u4e00-\u9fa5]{2,12}", tok) and not re.search(
                        "本科|硕士|大专|专科|博士|学士|全日制|统招|学院|大学|课程|主修|至今|学历|研究生|学位|荣誉|奖学金|排名|月", tok):
                    best["major"] = re.sub(r"专业$", "", tok) or tok
                    break
        break
    return best


def _work(text: str) -> dict:
    sec = _section(text, WORK_HEAD)
    lines = [l for l in (sec or text).splitlines() if l.strip()]
    best, best_key = {}, ""
    for i, l in enumerate(lines):
        r = RANGE.search(l)
        if not r:
            continue
        near = lines[max(0, i - 2):i + 3]
        if not sec and not COMPANY.search(" ".join(near)):
            continue
        if EDU_HEAD.search(l):
            continue
        if re.search("大学|学院", l) and not COMPANY.search(l):
            continue
        order = [l] + [x for k in (1, -1, 2, -2) if 0 <= i + k < len(lines) for x in [lines[i + k]]]
        comp = title = ""
        for x in order:
            x = RANGE.sub(" ", x)
            x = re.sub(r"(所在公司|公司名称|公司|职\s*位|岗位|所在部门)\s*[:：]", " ", x)
            if not comp:
                m = COMPANY.search(x)
                if m and not NOT_COMPANY.search(m.group(1)):
                    comp = m.group(1).lstrip("（(").strip()  # 「(外资…公司」去掉前面没配对的括号
                    x = x.replace(comp, " ")
            if not title:
                for tok in re.split(r"[\s|｜,，·•\-–—:：;；]+", x):
                    if 2 <= len(tok) <= 16 and TITLE.fullmatch(tok):
                        title = tok
                        break
            if comp and title:
                break
        if not comp:
            continue
        end = _ym(r.group(2))
        key = "9999" if end == "至今" else end
        if key > best_key:
            best_key = key
            best = {"company": comp, "work_time": f"{_ym(r.group(1))} 至 {end}"} | ({"title": title} if title else {})
    return best


def _spans(text: str) -> list:
    """工作经历里每段的 (开始月, 结束月)，结束月份算在内：2019.03–2021.02 是 24 个月。"""
    sec = _section(text, WORK_HEAD)
    if not sec:
        return []
    t = time.localtime()
    now = t.tm_year * 12 + t.tm_mon
    spans = []
    for r in RANGE.finditer(sec):
        a, b = _ym(r.group(1)), _ym(r.group(2))
        if a == "至今":
            continue
        s = int(a[:4]) * 12 + int(a[5:])
        e = now if b == "至今" else int(b[:4]) * 12 + int(b[5:]) + 1
        if 1970 * 12 < s < e <= now + 1 and (s, e) not in spans:
            spans.append((s, e))
    return sorted(spans)


def _merge(spans: list) -> list:
    out = []
    for s, e in spans:
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _work_years(text: str) -> float | None:
    """工作经历里各段时间合起来的年数（重叠只算一次，不算教育经历）。没有工作经历段落就不算。"""
    months = sum(e - s for s, e in _merge(_spans(text)))
    return round(months / 12, 1) if 0 < months <= 45 * 12 else None


def _career(text: str) -> dict:
    """跳槽频率（平均每份工作几年）和最长职业断档（月）。至少两段工作才算，实习不算断档。"""
    sp = _spans(text)
    if len(sp) < 2:
        return {}
    m = _merge(sp)
    total = sum(e - s for s, e in m)
    gaps = [b[0] - a[1] for a, b in zip(m, m[1:])]
    return {"avg_tenure": round(total / len(sp) / 12, 1), "max_gap": max([g for g in gaps if g > 0], default=0)}


def _grad(text: str) -> dict:
    """毕业年份：教育经历里最晚的结束年份；写「至今」的算在校。"""
    sec = _section(text, EDU_HEAD)
    if not sec:
        return {}
    ends = [_ym(r.group(2)) for r in RANGE.finditer(sec)]
    if not ends:
        return {}
    if "至今" in ends:
        return {"in_school": True}
    y = max(int(e[:4]) for e in ends)
    return {"grad_year": y} if 1970 < y <= time.localtime().tm_year + 6 else {}


def _salary(text: str) -> list | None:
    """期望薪资，统一成千元/月：[下限, 上限]。面议、年薪写法拿不准的留空。"""
    m = re.search(r"(?:期望薪资|期望月薪|薪资要求|期望薪酬|期望待遇)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*([kK千万]|元)?\s*(?:[-–—~～至到]\s*(\d+(?:\.\d+)?)\s*([kK千万]|元)?)?\s*(/\s*月|每月|元/月|/年|年薪|万/年)?", text)
    if not m or (m.group(5) and "年" in m.group(5)):
        return None
    lo, hi = float(m.group(1)), float(m.group(3) or m.group(1))
    unit = (m.group(4) or m.group(2) or "").lower()
    k = {"k": 1, "千": 1, "万": 10, "元": 0.001}.get(unit)
    if k is None:  # 没写单位：按数值大小猜
        k = 0.001 if lo >= 1000 else 1 if lo <= 200 else None
    if k is None:
        return None
    lo, hi = round(lo * k, 1), round(hi * k, 1)
    return [lo, hi] if 0.5 <= lo <= hi <= 500 else None


def _exp_city(text: str) -> str:
    m = re.search(r"(?:期望城市|期望地点|期望工作地点|意向城市|期望工作城市|工作地点)\s*[:：]\s*([\u4e00-\u9fa5、/，, ]{2,30})", text)
    return re.sub(r"\s+", "", m.group(1)).strip("、/，,") if m else ""


def _study(text: str) -> dict:
    sec = _section(text, EDU_HEAD) or text[:3000]
    out = {}
    # 专升本：明写的，或教育经历里一段大专、另一段本科（两段都带起止时间）
    rows = [l for l in sec.splitlines() if RANGE.search(l)]
    if re.search("专升本|专接本|专转本", text) or (any(re.search("大专|专科", l) for l in rows)
                                                  and any(re.search("本科|学士", l) and not re.search("大专|专科", l) for l in rows)):
        out["zsb"] = True
    if re.search("自考|自学考试|成人教育|成人高考|函授|网络教育|远程教育|非全日制|业余", sec):
        out["nonfull"] = True
    return out


def intent_of(text: str) -> str:
    m = re.search(r"(?:求职意向|应聘岗位|期望职位|意向岗位|应聘职位)\s*[:：]\s*([^\n|｜]{2,30})", text)
    return re.sub(r"\s+", " ", m.group(1)).strip(" ,，;；") if m else ""


def extract(text: str, filename: str = "") -> dict:
    head = "\n".join([l for l in text.splitlines() if l.strip()][:45])
    ph = re.search(r"(?<!\d)(1[3-9]\d)[\s-]?(\d{4})[\s-]?(\d{4})(?!\d)", text)
    em = re.search(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", text)
    city = re.search(r"(?:现居|居住地|所在地|现居住地|现居地址|城市|住\s*址)\s*[:：]\s*([\u4e00-\u9fa5]{2,3}?)(?:市|省|[\s|｜·\-,，]|$)", head, re.M)
    d = {"name": _name(text, filename), "gender": _gender(head), "age": _age(text, head), "years": _years(text),
         "phone": "".join(ph.groups()) if ph else "", "email": em.group(0) if em else "", "city": city.group(1) if city else "",
         "intent": intent_of(text), **_edu(text), **_work(text),
         "work_years": _work_years(text), "salary": _salary(text), "exp_city": _exp_city(text), **_study(text), **_career(text), **_grad(text)}
    return {k: v for k, v in d.items() if v}
