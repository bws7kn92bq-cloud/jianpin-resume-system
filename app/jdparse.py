"""从粘贴的整段 JD 里认出职位信息字段。只用规则、不调用模型；认不出就留空，由 HR 选填。"""
from __future__ import annotations

import re

_CITY = ("北京 上海 广州 深圳 杭州 南京 苏州 成都 重庆 武汉 西安 天津 长沙 郑州 青岛 宁波 东莞 佛山 合肥 厦门 福州 济南 大连 沈阳 无锡 "
         "昆明 南昌 南宁 贵阳 太原 石家庄 哈尔滨 长春 温州 嘉兴 绍兴 金华 台州 常州 南通 徐州 扬州 珠海 中山 惠州 泉州 海口 三亚 兰州 "
         "乌鲁木齐 呼和浩特 银川 西宁 拉萨 香港 澳门").split()
_LABEL = {"title": r"职位名称|岗位名称|招聘岗位|招聘职位|职位|岗位", "dept": r"所属部门|需求部门|部门", "city": r"工作地点|工作城市|工作地址|上班地点|办公地点|地点",
          "code": r"职位编号|岗位编号", "level": r"职级"}


def _field(jd: str, pat: str) -> str:
    m = re.search(rf"^[ \t【\[·•\-]*(?:{pat})[】\]]?[ \t]*[:：][ \t]*(\S[^\n]{{0,60}})", jd, re.M)
    return re.split(r"[；;|｜]", m.group(1))[0].strip() if m else ""


def _salary(jd: str) -> tuple[float | None, float | None]:
    m = re.search(r"(\d{1,3}(?:\.\d)?)\s*[kK千]?\s*[-–—~～至到]\s*(\d{1,3}(?:\.\d)?)\s*(?:[kK]|千(?!万))", jd)
    k = 1.0
    if not m:
        m = re.search(r"(\d(?:\.\d+)?)\s*万?\s*[-–—~～至到]\s*(\d(?:\.\d+)?)\s*万(?!元?\s*/?\s*年)", jd)
        k = 10.0
    if not m:
        m = re.search(r"(?<!\d)(\d{4,5})\s*[-–—~～至到]\s*(\d{4,6})(?!\d)\s*(?:元|/月|每月)", jd)
        k = 0.001
    if not m:
        return None, None
    a, b = round(float(m.group(1)) * k, 1), round(float(m.group(2)) * k, 1)
    return (a, b) if 0 < a <= b <= 500 else (None, None)


def fields(jd: str) -> dict:
    """{title, city, dept, code, level, hire_type, headcount, salary_min, salary_max}，没认出的键不出现。"""
    out = {k: v for k in _LABEL if (v := _field(jd, _LABEL[k]))}
    if "title" not in out:
        first = next((x.strip() for x in jd.splitlines() if x.strip()), "")
        first = re.split(r"\s{2,}|[|｜]|\d+\s*[-–~]\s*\d+\s*[kK]", first)[0].strip(" 【】[]#*")
        if 2 <= len(first) <= 24 and not re.search(r"[:：。；;，,]|职责|要求|描述|简介|公司", first):
            out["title"] = first
    city = out.get("city", "")
    hit = next((c for c in _CITY if c in city), "") or ("" if city else next((c for c in _CITY if re.search(rf"(?:base|坐标|驻)\s*[:：]?\s*{c}", jd, re.I)), ""))
    if hit:
        out["city"] = hit
    lo, hi = _salary(jd)
    if hi:
        out |= {"salary_min": lo, "salary_max": hi}
    m = re.search(r"(?:招聘人数|需求人数|招聘名额|人数)\s*[:：]?\s*(\d{1,3})|招(?:聘)?\s*(\d{1,3})\s*[人名]", jd)
    if m:
        out["headcount"] = int(m.group(1) or m.group(2))
    t = re.search(r"(?:工作性质|职位性质|用工形式|工作类型)\s*[:：]\s*(全职|兼职|实习)", jd)
    if t:
        out["hire_type"] = t.group(1)
    elif re.search(r"实习生?$", out.get("title", "")):
        out["hire_type"] = "实习"
    return out
