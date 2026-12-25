"""新版评分：公式、分档、三块占比、三类纠正。离线，不花钱。
运行：PYTHONPATH=. uv run python -W ignore tests/test_scoring.py"""
import asyncio, glob, os, sys, tempfile, time

os.environ.update(LLM_MOCK="1", JIANPIN_NO_MAIL_LOOP="1", JIANPIN_DB=tempfile.mktemp(suffix=".db"),
                  LLM_CACHE_DIR=tempfile.mkdtemp())  # 不碰正式缓存：清空接口会删缓存，删了就要重新花钱
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.screening import _criteria_block, assess, clean_blocks  # noqa: E402

FAIL = []


def ok(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAIL.append(msg)


# 财务岗：职能类 45 / 15 / 40；1 条硬性 + 3 条技能（3/2/1）
CRIT = [{"id": "c1", "type": "must", "weight": 1, "text": "本科及以上学历"},
        {"id": "c2", "type": "core", "weight": 3, "text": "熟悉企业会计准则与税务申报"},
        {"id": "c3", "type": "core", "weight": 2, "text": "能独立完成月结与财务报表"},
        {"id": "c4", "type": "core", "weight": 1, "text": "熟练使用用友或金蝶"},
        {"id": "c5", "type": "bonus", "weight": 1, "text": "有 IPO 经验"}]
PROF = {"family": "func", "blocks": {"exp": 45, "ach": 15, "skill": 40}, "criteria": CRIT}


def scr(fit, ach, skills, must="符合"):
    vs = {"c1": must, **dict(zip(("c2", "c3", "c4"), skills)), "c5": "未提及"}
    return {"results": [{"id": k, "verdict": v, "quotes": []} for k, v in vs.items()],
            "fit": {"level": fit, "years": 5, "quotes": []}, "achievement": {"level": ach, "quotes": []}}


print("公式与分档（圆桌给的三个例子）")
a = assess(CRIT, scr("同岗", "无", ["未提及"] * 3), PROF)
ok(a["tier"] == "B" and abs(a["total"] - 0.65) < 1e-6, f"同岗、技能和成果都没写 → 0.65 B（实际 {a['total']} {a['tier']}）")
a = assess(CRIT, scr("同岗", "有结果", ["未提及"] * 3), PROF)
ok(a["tier"] == "A" and abs(a["total"] - 0.755) < 1e-6 and a["probe"], f"同岗 + 有成果、技能没写 → 0.755 A 并附追问（实际 {a['total']} {a['tier']}）")
a = assess(CRIT, scr("转行", "无", ["部分符合"] * 3), PROF)
ok(a["tier"] == "C" and abs(a["total"] - 0.20) < 1e-6, f"照抄 JD 技能清单 → 0.20 C（实际 {a['total']} {a['tier']}）")

print("门槛与边界")
ok(assess(CRIT, scr("同岗", "可核验", ["符合"] * 3, must="不符合"), PROF)["tier"] == "C", "硬性不符合 → C，哪怕其他满分")
a = assess(CRIT, scr("同岗", "可核验", ["符合"] * 3, must="未提及"), PROF)
ok(a["tier"] == "B" and a["why"] == "必须满足的待确认", f"硬性没写 → 最高 B，并说明原因（{a['tier']}：{a['why']}）")
a = assess(CRIT, scr("转行", "可核验", ["符合"] * 3), PROF)
ok(a["tier"] != "A" and a["parts"]["ach"] == 0.4, f"转行者的成果最多按「有动作」计，且不进 A（{a['tier']} {a['total']}）")
a1 = assess(CRIT, scr("相近", "有动作", ["符合", "未提及", "未提及"]), PROF)
a2 = assess(CRIT, scr("同岗", "有动作", ["符合", "未提及", "未提及"]), PROF)
ok(a1["parts"]["skill"] < a2["parts"]["skill"], "技能「未提及」：同岗记半分，相近 / 转行记 0")
more = [*CRIT, {"id": "c6", "type": "core", "weight": 1, "text": "了解 Excel 函数"}]
b1 = assess(CRIT, scr("同岗", "有结果", ["符合"] * 3), PROF)
s2 = scr("同岗", "有结果", ["符合"] * 3); s2["results"].append({"id": "c6", "verdict": "符合", "quotes": []})
b2 = assess(more, s2, {**PROF, "criteria": more})
ok(b1["blocks"] == b2["blocks"], "加一条技能只稀释技能块内部，不改变经验 / 成果的占比")
legacy = {"results": [{"id": k, "verdict": "符合", "quotes": []} for k in ("c1", "c2", "c3", "c4", "c5")]}
ok("fit" not in assess(CRIT, legacy, PROF) and assess(CRIT, legacy, PROF)["tier"] == "A", "旧结果（没有经验对口 / 成果）按旧算法，历史数据照常显示")
ok(clean_blocks({"exp": 40, "ach": 20, "skill": 40}) and not clean_blocks({"exp": 50, "ach": 20, "skill": 40}), "三块占比必须合计 100")

print("新版：典型工作逐项 + 五块（人事专员）")
from app import kb  # noqa: E402
from app.screening import clean_tasks, default_blocks  # noqa: E402
HC = [{"id": "c1", "type": "must", "weight": 1, "text": "大专及以上学历"},
      {"id": "c2", "type": "core", "weight": 2, "text": "熟悉劳动合同法"},
      {"id": "c3", "type": "core", "weight": 1, "text": "熟练使用 Excel"}]
TK = clean_tasks(kb.KB["hr"]["levels"]["junior"]["tasks"])


def hp(level):
    return {"family": "func", "level": level, "tasks": TK, "industry": "", "blocks": default_blocks(level), "criteria": HC}


def v2(levels, deg="本科", must="符合", ach="有动作", tenures=(), years=3, major="对口"):
    return {"results": [{"id": "c1", "verdict": must, "quotes": []}, {"id": "c2", "verdict": "符合", "quotes": []},
                        {"id": "c3", "verdict": "部分符合", "quotes": []}],
            "tasks": [{"id": t["id"], "level": lv, "quotes": []} for t, lv in zip(TK, levels)],
            "achievement": {"level": ach, "quotes": []}, "education": {"degree": deg, "studying": False, "major_fit": major},
            "tenures": list(tenures), "years": years, "industry": {"level": "未写"}}


ALL = ["独立负责"] * 6
KMS = ["做过", "独立负责", "无", "无", "独立负责", "独立负责"]  # 像匡美龄：招聘、考勤没做过
a = assess(HC, v2(ALL), hp("junior"))
ok(a["tier"] == "A" and a["fit"] == "同岗", f"6 项典型工作都独立负责 → A（{a['tier']} {a['total']}）")
a = assess(HC, v2(KMS, deg="硕士", major="相近"), hp("junior"))
ok(a["tier"] != "A" and any("学历（硕士）高于岗位要求" in h and "招聘执行" in h for h in a["hints"]),
   f"学历高但缺招聘、考勤 → 不进 A，附说明写清缺哪几项（{a['tier']}：{a['hints']}）")
lo, hi = assess(HC, v2(KMS, deg="大专"), hp("campus")), assess(HC, v2(KMS, deg="硕士"), hp("campus"))
ok(hi["total"] > lo["total"], f"校招：学历高出要求加分（大专 {lo['total']} < 硕士 {hi['total']}）")
for lv in ("junior", "mid"):
    lo, hi = assess(HC, v2(KMS, deg="大专"), hp(lv)), assess(HC, v2(KMS, deg="硕士"), hp(lv))
    ok(hi["total"] == lo["total"], f"社招（{lv}）：学历只当门槛，不加分")
a = assess(HC, v2(KMS, deg="本科"), hp("junior"))
ok(not any("学历" in h for h in a["hints"]), "本科对大专要求不算「学历明显高于」，不出提示")
a = assess(HC, v2(ALL, must="未提及"), hp("junior"))
ok(a["tier"] == "B" and "待确认" in a["why"] and a["probe"], f"学历没写 → 待确认，最高 B（{a['why']}）")
a = assess(HC, v2(ALL, tenures=[5, 8, 30]), hp("junior"))
b = assess(HC, v2(ALL), hp("junior"))
ok(any("不满 18 个月" in h for h in a["hints"]) and a["total"] == b["total"], "职能岗最近两段不满 18 个月 → 只提示，分数不变")
a = assess(HC, v2(ALL, years=8), hp("junior"))
ok(any("资历高于岗位" in h for h in a["hints"]) and a["total"] == b["total"], "初级岗 8 年经验 → 提示资历偏高，分数不变")
a = assess(HC, v2(["无"] * 6, ach="可核验", years=0), hp("mid"))
ok(a["tier"] == "C" and a["parts"]["ach"] == 0.4, f"中级岗典型工作一项没做过 → C，成果最多按「有动作」计（{a['tier']} {a['total']}）")
ok(kb.banned("男性优先") and kb.banned("年龄 35 岁以下") and not kb.banned("3 年以上人事经验"), "歧视性条件识别")

print("纠正类型：偏好不进判断样例")
cal = [{"criterion_id": "c2", "verdict": "符合", "evidence": "事实样例", "reason": "看漏了", "kind": "fact"},
       {"criterion_id": "c3", "verdict": "不符合", "evidence": "偏好样例", "reason": "我不喜欢", "kind": "pref"},
       {"criterion_id": "fit", "verdict": "同岗", "evidence": "出纳兼总账", "reason": "兼做总账算同岗", "kind": "scale"}]
blk = _criteria_block(CRIT, cal, "负责总账核算的会计岗位")
ok("事实样例" in blk and "出纳兼总账" in blk and "偏好样例" not in blk, "事实 / 尺度纠正进入提示词；「我的偏好不同」不进")

print("接口：建岗、初筛、改占比、纠正")
c = TestClient(app)
job = c.post("/api/jobs", json={"jd": "岗位：Java 后端开发工程师\n任职要求：3 年以上 Java 经验"}).json()
jid = job["id"]
ok(job["profile"].get("family") == "tech" and job["profile"].get("role"), f"拆 JD 时给出岗位类型和同岗定义（{job['profile'].get('family')}）")
ok(all(x["weight"] in (1, 2, 3) for x in job["profile"]["criteria"]), "技能权重只有 关键 3 / 重要 2 / 一般 1")
pdfs = sorted(glob.glob("data/real/简历库_去重/*.pdf"))[:3]
c.post(f"/api/jobs/{jid}/resumes", files=[("files", (os.path.basename(p), open(p, "rb").read(), "application/pdf")) for p in pdfs])
for _ in range(100):
    rs = c.get(f"/api/jobs/{jid}/results").json()["resumes"]
    if rs and all(r["status"] in ("done", "failed") for r in rs):
        break
    time.sleep(0.1)
done = [r for r in rs if r["status"] == "done"]
ok(job["profile"].get("tasks") and job["profile"].get("level") == "mid", "拆 JD 时给出典型工作和级别")
ok(done and all("tasks" in r["result"] and "achievement" in r["result"] and r["assessment"].get("v") == 2 for r in done),
   f"初筛结果按典型工作逐项判断（{len(done)} 份）")
ok(all(r["assessment"].get("why") for r in done), "每份都有一句分档理由")
before = [r["assessment"]["total"] for r in done]
r = c.put(f"/api/jobs/{jid}/blocks", json={"family": "tech", "blocks": {"exp": 50, "ach": 30, "skill": 30, "ind": 0, "edu": 0}})
ok(r.status_code == 400, "占比合计不是 100 → 400")
r = c.put(f"/api/jobs/{jid}/blocks", json={"family": "tech", "blocks": {"exp": 20, "ach": 20, "skill": 50, "ind": 0, "edu": 10}}).json()
ok(r["reassessed"] == len(done) and r["version"] == job["version"], f"改占比后重算 {r['reassessed']} 份，不升标准版本")
after = [x["assessment"]["total"] for x in c.get(f"/api/jobs/{jid}/results").json()["resumes"] if x["status"] == "done"]
ok(sorted(before) != sorted(after), "改占比后总分随之变化")
rid = done[0]["id"]
ok(c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "fit", "verdict": "符合", "kind": "fact"}).status_code == 400,
   "纠正经验对口只能选 同岗 / 相近 / 转行")
ok(c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "c2", "verdict": "符合", "kind": "xx"}).status_code == 400, "纠正类型不对 → 400")
c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "fit", "verdict": "同岗", "kind": "scale", "reason": "外包也算"})
L = c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "c2", "verdict": "不符合", "kind": "pref", "reason": "不喜欢"}).json()
ok(len(L["calibration"]) == 2 and {x["kind"] for x in L["calibration"]} == {"scale", "pref"}, "两条纠正都记录，带类型")
learn = c.get("/api/learning").json()
j = next(x for x in learn["jobs"] if x["id"] == jid)
ok(j["lessons"] == 1, f"学习中心只把非偏好的算作判断样例（{j['lessons']} 条）")
ok(any(x["criterion"] == "经验对口" for x in learn["items"]), "学习中心能显示「经验对口」的纠正")
ok(c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "t1", "verdict": "符合", "kind": "fact"}).status_code == 400
   and c.post(f"/api/resumes/{rid}/feedback", json={"criterion_id": "t1", "verdict": "做过", "kind": "fact"}).status_code == 200,
   "纠正典型工作只能选 独立负责 / 做过 / 协助 / 无")
crit = job["profile"]["criteria"]
r = c.put(f"/api/jobs/{jid}/criteria", json={"criteria": crit + [{"text": "男性优先，35 岁以下", "type": "bonus"}]})
mc = [x for x in r.json()["profile"]["criteria"] if x.get("manual")]
ok(r.status_code == 200 and "男性优先，35 岁以下" in [x["text"] for x in mc], "手动加「男性优先，35 岁以下」→ 允许，标为人工核对")
MC = HC + [{"id": "c9", "type": "must", "weight": 1, "text": "限男性", "manual": True}]
ok(assess(MC, v2(ALL), hp("junior")) == assess(HC, v2(ALL), hp("junior")), "人工核对项即使设成硬性，也不影响分数和档位")
ok(not any(kb.banned(t) for t in ("熟悉生育津贴申领", "户口落户手续办理", "负责员工年龄结构分析", "民族地区市场开拓经验", "身高体重数据建模")),
   "生育津贴、年龄结构分析这类正常工作不算个人特征")
ok(all(kb.banned(t) for t in ("限女性", "年龄 35 岁以下", "已婚已育优先", "本地户籍", "形象气质佳", "身高165以上", "少数民族优先", "生育计划")),
   "真正的个人特征要求都能识别")
for k, v in (("skills", ["男性优先", "熟悉劳动法"]), ("bonus", ["35 岁以下"])):
    mj = c.post("/api/jobs/manual", json={"title": "人事专员", "years": 1, "skills": ["熟悉劳动法"], k: v}).json()
    ok([x["text"] for x in mj["profile"]["criteria"] if x.get("manual")] == v[:1], f"手填 {k} 里的特殊要求 → 允许，标为人工核对")
m = c.post("/api/jobs/manual", json={"title": "人事专员", "edu": "大专", "years": 1, "skills": ["熟悉劳动法"]}).json()
ok(m["profile"]["kb"] == "hr" and len(m["profile"]["tasks"]) == 6 and m["profile"]["level"] == "junior" and m["profile"]["blocks"]["edu"] == 0,
   "手填「人事专员」1 年经验 → 社招初级，带上知识库 6 项典型工作，教育不计分")

print("筛选条件、档位线、岗位级别")
from app.screening import check_filters, clean_filters  # noqa: E402
from app.info import extract as ex  # noqa: E402
F = clean_filters({"degree": "本科", "years": [3, 5], "age": [None, 35], "gender": "女", "cities": ["深圳"], "salary_max": 20, "bogus": 1})
ok(set(F) == {"degree", "years", "age", "gender", "cities", "salary_max"}, "筛选条件只留认识的项")
I = {"degree": "本科", "work_years": 4.5, "age": 30, "gender": "女", "exp_city": "深圳", "salary": [15, 20]}
ok(check_filters(F, I) == ([], []), "都符合 → 不拦")
fail, unk = check_filters(F, {**I, "degree": "大专", "age": 40})
ok(len(fail) == 2 and not unk, f"学历、年龄不符合都列出来（{fail}）")
fail, unk = check_filters(F, {"degree": "硕士"})
ok(not fail and len(unk) == 5, f"简历没写的不算不符合，只标出来（{unk}）")
ok(check_filters({"years": [3, 5]}, {"work_years": 5.6})[0] == [], "年限 3–5 年：5 年多也算")
ok(check_filters(clean_filters({"no_zsb": True, "fulltime": True}), {"zsb": True, "nonfull": True})[0].__len__() == 2, "专升本、非全日制能拦")
a0 = assess(HC, v2(ALL), hp("junior"))
a1 = assess(HC, v2(ALL), {**hp("junior"), "filters": {"gender": "男"}}, {"gender": "女"})
ok(a0["tier"] != "C" and a1["tier"] == "C" and a1["total"] == a0["total"] and a1["filter_fail"], "不符合筛选条件 → C 档，分数不变")
a2 = assess(HC, v2(ALL), {**hp("junior"), "filters": {"gender": "男"}}, {})
ok(a2["tier"] == a0["tier"] and a2["filter_unknown"], "简历没写性别 → 档位不变，标「简历没写」")
mid = assess(HC, v2(["做过"] * 6), hp("junior"))
hi = assess(HC, v2(["做过"] * 6), {**hp("junior"), "lines": {"a": 95, "b": 90}})
lo = assess(HC, v2(["做过"] * 6), {**hp("junior"), "lines": {"a": 30, "b": 10}})
ok(hi["tier"] == "C" and lo["tier"] == "A" and hi["lines"] == [95, 90], f"档位线可以按职位改（默认 {mid['tier']}，调高 {hi['tier']}，调低 {lo['tier']}）")
e = ex("性别：女\n期望薪资：15-20K\n期望城市：深圳\n工作经历\n2019.03 - 2021.02 某公司 会计\n2021.03 - 2023.02 某公司 会计\n教育背景\n2012.09-2015.06 某职业学院 大专\n2016.03-2018.06 某大学 本科")
ok(e.get("salary") == [15.0, 20.0] and e.get("exp_city") == "深圳" and e.get("work_years") == 4.0 and e.get("zsb"),
   f"认出期望薪资、期望城市、工作年限合计、专升本（{e.get('salary')} {e.get('exp_city')} {e.get('work_years')} {e.get('zsb')}）")
j2 = c.post("/api/jobs", json={"jd": "岗位：Java 后端开发工程师\n工作地点：深圳\n任职要求：本科及以上学历\n3 年以上 Java 经验", "grade": "campus",
                               "info": {"title": "Java 开发", "city": "深圳"}}).json()
ok(j2["profile"]["level"] == "campus" and j2["std"]["blocks"]["edu"] > 0, f"第 2 步改成校招 → 按校招比例配分，教育背景计分（{j2['std']['blocks']}）")
ok(j2["profile"]["filters"].get("cities") == ["深圳"], f"工作城市从 JD 带到筛选条件（{j2['profile']['filters']}）")
std = j2["std"]
body = {"role": std.get("role", ""), "industry": std.get("industry", ""), "level": "campus", "blocks": std["blocks"], "tasks": std["tasks"], "criteria": std["criteria"]}
pv = c.post(f"/api/jobs/{j2['id']}/standard/preview", json={**body, "lines": {"a": 40, "b": 60}}).json()
ok(pv["ok"] is False and "A 档线" in pv["msg"], "A 线低于 B 线 → 预览直接提示")
pv = c.post(f"/api/jobs/{jid}/standard/preview", json={**{k: v for k, v in body.items()}, **{"blocks": job["std"]["blocks"] if "std" in job else {}}})
r = c.put(f"/api/jobs/{j2['id']}/standard", json={**body, "lines": {"a": 80, "b": 50}, "filters": {"age": [None, 35]}}).json()
ok(r.get("changed") == "points" and r["profile"]["lines"] == {"a": 80, "b": 50} and r["profile"]["filters"]["age"] == [[None, 35]],
   "只改档位线 / 筛选条件 → 不升标准版本、不扣点")
L = c.get("/api/library", params={"x": '{"gender": "女", "score": [70, 100]}'})
ok(L.status_code == 200, "简历库支持表头筛选参数")

F2 = clean_filters({"age": [[20, 25], [30, 35]], "years": [[1, 3]], "grad": ["fresh", "2028+"], "tenure_min": 2, "gap_max": 6})
ok(F2["age"] == [[20, 25], [30, 35]] and F2["grad"] == ["fresh", "2028+"], "年龄、经验可以多选")
ok(check_filters(F2, {"age": 32})[0] == [] and check_filters({"age": F2["age"]}, {"age": 27})[0], "年龄多选：满足其中一段就行，都不在才不满足")
ok(check_filters({"years": [[5, 10]], "grad": ["2028+"]}, {"years": 1, "grad_year": 2028})[0] == [], "经验要求：年限和毕业年份满足一个就行")
e2 = ex("工作经历\n2018.03 - 2019.02 甲公司 会计\n2020.03 - 2023.02 乙公司 会计\n教育背景\n2014.09-2018.06 某大学 本科")
ok(e2.get("avg_tenure") == 2.0 and e2.get("max_gap") == 12 and e2.get("grad_year") == 2018, f"认出跳槽频率、职业断档、毕业年份（{e2}）")
ok(check_filters({"tenure_min": 3, "gap_max": 6}, e2)[0].__len__() == 2, "跳槽太频繁、断档太长都能拦")


print("HR 评审后的修正")
a = assess(HC, v2(["无"] * 6, ach="可核验", years=16), hp("mid"))
ok(a["tier"] == "B" and any("电话" in x for x in a["probe"]), f"同类工作 16 年、简历几乎没写做过什么 → B + 建议电话，不当转行（{a['tier']} {a['why']}）")
a = assess(HC, v2(ALL, must="部分符合"), hp("junior"))
ok(a["tier"] == "B" and "大专及以上学历" in a["must_verify"], f"硬性条件只部分符合 → 待确认，最高 B（{a['tier']}）")
CT = [{"id": "t1", "text": "后端接口开发", "weight": 3}, {"id": "t2", "text": "数据库设计与优化", "weight": 2},
      {"id": "t3", "text": "参与代码评审，编写单元测试", "weight": 2}, {"id": "t4", "text": "与产品、测试协作推进需求", "weight": 2}]
CP = {"family": "tech", "level": "mid", "tasks": CT, "industry": "", "blocks": default_blocks("mid"), "criteria": HC}
s4 = v2(["独立负责", "独立负责", "无", "无"]); s4["tasks"] = [{"id": t["id"], "level": lv, "quotes": []} for t, lv in zip(CT, ["独立负责", "独立负责", "无", "无"])]
ok(kb.common_task(CT[2]["text"]) and kb.common_task(CT[3]["text"]) and not kb.common_task(CT[0]["text"]), "认出代码评审、配合产品测试这类人人都做的事")
a = assess(HC, s4, {**CP, "lines": {"a": 60, "b": 40}})
ok(a["tier"] == "A", f"核心工作都独立负责、只是没写代码评审 → 不再卡在 B（{a['tier']} {a['total']}）")
fl = {"criteria": HC, "filters": {"years": [[2, None]]}, "tasks": TK, "level": "junior", "family": "func", "blocks": default_blocks("junior")}
a = assess(HC, v2(ALL, years=1.8), fl, {"years": 7.2})
ok(a["tier"] != "C" and any("差一点" in x for x in a["filter_unknown"]), f"要 2 年、AI 判断同类 1.8 年 → 待确认不淘汰（{a['tier']} {a['filter_unknown']}）")
a = assess(HC, v2(ALL, years=7), fl, {"years": 2.2})
ok(not a["filter_fail"], "年限以 AI 判断的同类年数为准，不用自动识别的总年限")
a = assess(HC, v2(ALL, years=0.5), fl, {"years": 7.2})
ok(a["tier"] == "C" and a["filter_fail"], "只有实习（同类 0.5 年）→ 不满足 2 年")

YC = HC + [{"id": "c4", "type": "must", "weight": 1, "text": "3 年以上软件开发工作经验"}]
sy = v2(ALL, years=2.6); sy["results"].append({"id": "c4", "verdict": "不符合", "quotes": []})
a = assess(YC, sy, {**hp("junior"), "criteria": YC})
ok(a["tier"] == "B" and a["must_verify"] == ["3 年以上软件开发工作经验"], f"要 3 年、AI 判同类 2.6 年 → 待确认，不进 C（{a['tier']}）")
sy["years"] = 1
ok(assess(YC, sy, {**hp("junior"), "criteria": YC})["tier"] == "C", "只有 1 年 → 仍然不满足")

print("HR 评审第 1 轮后的修正")
sd = v2(ALL, must="不符合", deg="未写")
a = assess(HC, sd, hp("junior"))
ok(a["tier"] == "B" and "大专及以上学历" in a["must_unknown"], f"简历没写学历 → 没写（最高 B），不是不够（{a['tier']}）")
ok(assess(HC, v2(ALL, must="不符合", deg="高中"), hp("junior"))["tier"] == "C", "写了高中 → 学历不够，C")
st = v2(ALL, years=0.4); st["education"]["studying"] = True; st["results"].append({"id": "c4", "verdict": "部分符合", "quotes": []})
ok(assess(YC, st, {**hp("junior"), "criteria": YC})["tier"] == "C", "在校生、同类 0.4 年对 3 年要求 → 差得远，C")
st2 = v2(ALL, years=0, tenures=[60, 40]); st2["results"].append({"id": "c4", "verdict": "部分符合", "quotes": []})
ok(assess(YC, st2, {**hp("junior"), "criteria": YC})["tier"] == "B", "有全职经历、只是年数没算出来 → 仍然待确认")
fu = {**fl, "filters": {"years": [[1, 3]]}}
a = assess(HC, v2(ALL, years=7), fu, {})
ok(not a["filter_fail"] and any("高于要求" in h for h in a["hints"]), "年限填 1–3 年、候选人 7 年 → 不淘汰，只提示薪资预期")
TT = [{"id": "t1", "text": "后端接口开发", "weight": 3}, {"id": "t2", "text": "参与代码评审，编写单元测试", "weight": 2}]
s5 = v2(ALL); s5["tasks"] = [{"id": "t1", "level": "独立负责", "quotes": []}, {"id": "t2", "level": "无", "quotes": []}]
a = assess(HC, s5, {**CP, "tasks": TT})
ok(abs(a["parts"]["exp"] - round((3 * 1 + 2 * 0.35) / 5, 4)) < 0.02, f"通用工作没写按「协助」计分（{a['parts']['exp']}）")

print("HR 评审第 2 轮后的修正")
a = assess(HC, v2(ALL, years=1.2, tenures=[14]), fl, {})
ok(a["tier"] == "B" and any("不够要求" in x for x in a["filter_unknown"]), f"筛选要 2 年、有全职、同类 1.2 年 → 待确认最高 B（{a['tier']} {a['filter_unknown']}）")
st3 = v2(ALL, years=0.6); st3["education"]["studying"] = True
ok(assess(HC, st3, fl, {})["tier"] == "C", "筛选要 2 年、在读、同类 0.6 年 → C")
a = assess(HC, v2(ALL, years=1.8), fl, {})
ok(a["tier"] == "B" and "年限" in a["why"], f"差一点也最高 B，不能直接进 A（{a['tier']}）")
TT2 = [{"id": "t1", "text": "后端接口开发", "weight": 3}, {"id": "t2", "text": "参与代码评审，编写单元测试", "weight": 3}, {"id": "t3", "text": "与产品、测试协作推进需求", "weight": 2}]
s6 = v2(ALL); s6["tasks"] = [{"id": "t1", "level": "独立负责", "quotes": []}, {"id": "t2", "level": "无", "quotes": []}, {"id": "t3", "level": "无", "quotes": []}]
a = assess(HC, s6, {**CP, "tasks": TT2})
ok(a["fit"] == "相近", f"协助补分不参与同岗认定（{a['fit']} exp={a['parts']['exp']}）")
s7 = v2(ALL); s7["results"][1]["verdict"] = "不符合"; s7["results"][2]["verdict"] = "不符合"
ok(assess(HC, s7, hp("junior"))["tier"] == "C", "技能都没依据 → 不进 B")
s8 = v2(ALL); s8["results"][1]["verdict"] = "不符合"; s8["results"][2]["verdict"] = "符合"
a = assess(HC, s8, hp("junior"))
ok(a["tier"] == "B", f"技能满足度 1/3 → 不进 A（{a['tier']} {a['why']}）")
a = assess(HC, v2(["做过", "协助", "无", "无", "无", "无"], ach="无", years=8), hp("mid"))
ok(a["tier"] == "B" and a["fit"] == "相近" and any("电话" in x for x in a["probe"]), f"相近 + 分数低 + 同类 8 年 → B + 建议电话（{a['tier']} {a['fit']} {a['total']}）")
fd = {**fl, "filters": {"degree": "大专"}}
a = assess(HC, v2(ALL, deg="中专及以下"), fd, {})
ok(a["tier"] == "C" and a["filter_fail"], "自动识别没认出学历时用 AI 读出的学历：中专 → 不满足大专")
a = assess(HC, v2(ALL, must="不符合", deg="大专"), {**hp("junior"), "filters": {"degree": "大专"}}, {"degree": "大专"})
ok(a["tier"] == "A", "学历已在筛选里选了，同样的纯学历必须条件不再重复判断")

print("实习：校招算、社招不算")
si = v2(["无"] * 6, years=0); si["intern_months"] = 8
for t in si["tasks"]:
    t["intern_level"] = "做过"
ac, aj = assess(HC, si, hp("campus")), assess(HC, si, hp("junior"))
ok(ac["parts"]["exp"] > 0.5 and aj["parts"]["exp"] == 0, f"实习做过的工作：校招算、社招不算（校招 {ac['parts']['exp']} / 社招 {aj['parts']['exp']}）")
ok(ac["tier"] != "C" and aj["tier"] == "C", f"只有实习：校招不进 C、社招进 C（{ac['tier']} / {aj['tier']}）")
fc = {**fl, "level": "campus", "filters": {"years": [[1, None]]}, "blocks": default_blocks("campus")}
si2 = v2(ALL, years=0.5); si2["intern_months"] = 8
ok(not assess(HC, si2, fc, {})["filter_fail"], "校招要 1 年：全职 0.5 年 + 实习 8 个月 → 满足")
ok(assess(HC, si2, {**fl, "filters": {"years": [[1, None]]}}, {})["tier"] != "A", "社招要 1 年：实习不算 → 不进 A")
sr = v2(ALL); sr["recent"] = "不同类"
ok(any("最近一段" in h for h in assess(HC, sr, hp("junior"))["hints"]), "A 档里最近一段工作不同类 → 提示，不改分档")


print("30 份试跑后的修正")
sk = v2(["做过"] * 6, years=0, tenures=[60, 48]); sk["results"].append({"id": "c4", "verdict": "不符合", "quotes": []})
a = assess(YC, sk, {**hp("junior"), "criteria": YC})
ok(a["tier"] == "B" and a["must_verify"], f"年限必须条件判不符合、但有全职且经验对口 → 待确认 B（{a['tier']}）")
sk2 = v2(["无"] * 6, years=0, tenures=[60]); sk2["results"].append({"id": "c4", "verdict": "不符合", "quotes": []})
ok(assess(YC, sk2, {**hp("mid"), "criteria": YC})["tier"] == "C", "转行的人年限不够 → 仍然 C")
sh = v2(["无"] * 6, years=4); sh["recent"] = "不同类"
ok(assess(HC, sh, hp("mid"))["tier"] == "C", "最近一段做的是别的事 → 不走「写得少的老手」通道")

print("读成乱码的简历")
from app import parse
ok(parse._garbled("\x00" * 80 + "Java 2015/4") and not parse._garbled("做过行政前台\n\x00\n负责采购登记盘点等工作"), "大半是空字符 → 乱码；夹几个项目符号 → 正常")
ok("\x00" not in parse.normalize("负责\x00采购"), "看不见的空字符去掉")

ts = v2(["做过", "协助", "无", "无", "无", "无"], years=0.5, tenures=[60, 48]); ts["results"].append({"id": "c4", "verdict": "不符合", "quotes": []})
a = assess(YC, ts, {**hp("junior"), "criteria": YC})
ok(a["tier"] == "C" and a["must_fail"], f"只是相近（如测试投开发）、同类年数不到要求一半 → 不兜底，C（{a['tier']}）")
print("\n全部通过" if not FAIL else f"\n有失败：{len(FAIL)} 项")
sys.exit(1 if FAIL else 0)
