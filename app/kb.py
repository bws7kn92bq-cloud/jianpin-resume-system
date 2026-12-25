"""岗位知识库：按「岗位类 × 级别」写好 HR 普遍看重什么。新建职位时和 JD 一起交给模型拆筛选标准。
依据见 research/打分规则调研/D_汇总方案.md。权重是起点，要用 HR 标注校准。
首批只写了人事类；其他岗位类先按级别给默认权重，典型工作由模型从 JD 里拆。"""
from __future__ import annotations

import re

LEVELS = {"campus": "校招 / 应届", "junior": "初级（社招）", "mid": "中级", "mgr": "管理"}

# 五块占比（合计 100）：经验对口 / 技能 / 成果 / 行业场景 / 教育
LEVEL_BLOCKS = {
    "campus": {"exp": 35, "skill": 30, "ach": 10, "ind": 5, "edu": 20},   # 只有校招 / 应届看教育
    "junior": {"exp": 45, "skill": 30, "ach": 15, "ind": 10, "edu": 0},   # 社招：学历只当门槛
    "mid": {"exp": 40, "skill": 30, "ach": 20, "ind": 10, "edu": 0},
    "mgr": {"exp": 35, "skill": 15, "ach": 35, "ind": 15, "edu": 0},
}

# 多短算「短期经历」（月）：只提示，不扣分
SHORT_STINT = {"sales": 6, "tech": 12, "func": 18, "admin": 18, "general": 12}
SHORT_STINT_MGR = 24

_HR_TASKS = [
    ("员工入转调离手续办理与人事档案管理", 3),
    ("劳动合同签订、续签、到期管理", 3),
    ("招聘执行：发布职位、筛选简历、安排面试、入职跟进", 2),
    ("考勤统计与异常处理、薪酬社保核算或数据提供", 2),
    ("员工关系：离职面谈、协商解除、劳动争议处理", 1),
    ("人事文书与制度：通知、协议、规章制度起草", 1),
]

KB = {
    "hr": {
        "name": "人事 / HR",
        "family": "func",
        "match": r"人事|人力资源|\bHR(BP|G)?\b|招聘专员|招聘主管|薪酬|绩效专员|员工关系|培训专员|HRBP",
        "levels": {
            "junior": {
                "title": "人事专员 / HR 助理",
                "role": "独立办理员工入转调离、劳动合同、考勤与招聘执行等日常人事事务的人事专员岗位",
                "tasks": _HR_TASKS,
                "musts": ["大专及以上学历", "1 年以上人事领域工作经验（应届岗位不设）"],
                "skills": ["熟悉劳动合同法、社保公积金政策", "熟练使用 Excel（函数、数据透视）", "使用过人事系统或考勤系统"],
                "ach_examples": {"可核验": "「独立负责 300 人公司考勤，月度差错率从 3% 降到 0.5%」",
                                 "有结果": "「搭建入职流程手册，新员工入职当天完成全部手续」",
                                 "有动作": "「每月完成全员考勤统计并提交薪酬组」"},
                "flags": ["只写「协助」没有独立负责的模块", "人事内容只占兼职行政工作的一小部分"],
            },
            "mid": {
                "title": "人事主管 / 资深 HR",
                "role": "独立负责两个以上人事模块（招聘、薪酬绩效、员工关系等）并能制定流程制度的人事岗位",
                "tasks": _HR_TASKS + [("人事制度、流程的制定与落地", 2)],
                "musts": ["本科及以上学历（视公司规模可放宽到大专）", "3 年以上人事领域工作经验"],
                "skills": ["精通劳动法规，能独立处理劳动争议", "能做人力成本或人员数据分析", "熟悉薪酬绩效体系设计"],
                "ach_examples": {"可核验": "「主导校招，3 个月到岗 40 人，招聘周期从 45 天缩短到 28 天」",
                                 "有结果": "「推动上线 e-HR 系统，全员入转调离线上化」",
                                 "有动作": "「负责劳动仲裁案件对接与材料准备」"},
                "flags": ["年限够但始终只做单一事务性模块", "头衔为主管但没有任何独立负责的事项"],
            },
            "mgr": {
                "title": "人事经理 / HRD",
                "role": "统筹企业人力资源各模块、带领人事团队并参与组织与人才规划的管理岗位",
                "tasks": [("人力资源规划与年度预算", 3), ("带领人事团队，分工与考核", 3), ("薪酬绩效体系设计与优化", 2),
                          ("组织架构调整与关键岗位招聘", 2), ("员工关系与劳动风险管控", 1), ("企业文化与培训体系", 1)],
                "musts": ["本科及以上学历", "5 年以上人事工作经验，其中 2 年以上管理经验"],
                "skills": ["熟悉人力资源六大模块", "有组织诊断或人才盘点经验", "精通劳动法规与用工风险管理"],
                "ach_examples": {"可核验": "「搭建绩效体系覆盖 800 人，年度主动离职率从 22% 降到 14%」",
                                 "有结果": "「完成两次组织架构调整并平稳落地」",
                                 "有动作": "「负责年度人力预算编制」"},
                "flags": ["管理幅度和团队人数完全没写", "只有大公司单一模块经历，没有统筹经验"],
            },
        },
    },
}


def match(jd: str) -> str | None:
    head = jd[:400]
    for k, e in KB.items():
        if re.search(e["match"], head, re.I):
            return k
    return None


def prompt_block(key: str | None) -> str:
    """给 JD 拆解模型看的知识库条目（该岗位类的三个级别）。"""
    if not key or key not in KB:
        return ""
    e = KB[key]
    out = [f"## 岗位知识库：{e['name']}（HR 普遍做法，JD 没写到的可以参考补全，JD 写明的以 JD 为准）"]
    for lv, x in e["levels"].items():
        out.append(f"### {LEVELS[lv]}（level={lv}）：{x['title']}")
        out.append(f"- 同岗定义：{x['role']}")
        out.append("- 典型工作：" + "；".join(f"{t}（分量 {w}）" for t, w in x["tasks"]))
        out.append("- 常见门槛：" + "；".join(x["musts"]))
        out.append("- 常见技能：" + "；".join(x["skills"]))
    return "\n".join(out)


def entry(key: str | None, level: str) -> dict | None:
    if key in KB:
        return KB[key]["levels"].get("junior" if level == "campus" else level)
    return None


# 个人特征类要求（妇女权益保障法第 43 条、人社厅发〔2024〕47 号）：有的岗位确有特殊要求，不拦，但只给 HR 人工核对，
# 不送模型、不计分——这些信息送模型前已隐去，硬判只会全部「未提及」，把所有人压到 B 档。
_BANNED = re.compile(r"男性|女性|限男|限女|男士|女士|性别|\d{2}\s*(周)?岁|年龄(?!结构|分布|分析|数据|段用户)|已婚|未婚|已育|未育|婚育"
                     r"|生育(?!津贴|保险|险|登记|待遇|报销)|籍贯|户籍(?!办理|迁移|手续)|户口(?!办理|迁移|落户|手续)|本地人"
                     r"|民族(?!地区|市场|文化|音乐|舞蹈|工艺|品牌)|汉族"
                     r"|身高(?!体重|数据)|(?<!身高)体重(?!管理|数据)|相貌|形象(?:好|佳|气质)|颜值|五官|政治面貌|党员|宗教|健康状况|家庭稳定|无不良嗜好")


def banned(text: str) -> str | None:
    m = _BANNED.search(text)
    return m.group(0) if m else None


def manual_flag(text: str, force: bool = False) -> dict:
    return {"manual": True} if force or banned(text) else {}


# 人人都做、简历里却很少写的事：照样计分，但不用来卡「主要工作做过一半才能进 A」
_COMMON = re.compile(r"code ?review|代码评审|代码审查|单元测试|单测|(配合|协同|协作|对接).{0,8}(产品|测试|设计|研发|开发|各部门|业务部门|团队)"
                     r"|(与|和|跟)(产品|测试|设计|研发|开发|各部门|业务部门)[、，,和与及/]{0,2}(产品|测试|设计|研发|开发)?.{0,4}(协作|配合|对接|沟通)|上级(安排|交办)|领导(安排|交办)|交办的?其他|其他(临时)?(工作|事务)|技术文档|文档(编写|撰写|维护)|周报|月报|团队氛围|知识分享", re.I)


def common_task(text: str) -> bool:
    return bool(_COMMON.search(text or ""))


# 「2 年以上企业法务或律所工作经验」这类年限门槛：取出年数
YRS_MUST = re.compile(r"(\d{1,2})\s*(?:年及以上|年以上|\+\s*年)")


def must_years(text: str) -> int | None:
    m = YRS_MUST.search(text or "") if re.search(r"经验|经历", text or "") else None
    return int(m.group(1)) if m else None
