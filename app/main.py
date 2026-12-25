"""鉴聘 Web 服务。启动：./start.sh"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import secrets
import time

from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, files, mailbox
from .info import extract as extract_info
from .agreement import disagreements, pairwise, system_key, tier_agreement, topk_overlap, TIER_VAL
from . import parse
from .llm import USAGE, LLMError, clear_cache, providers
from .parse import extract_text
from .redact import redact
from . import jdparse, kb, outreach
from .screening import clean_filters, clean_lines, filter_label
from .screening import (ACH, FAMILIES, FIT, KEYS3, KEYS5, TASK, TYPES, VERDICTS, _cal, assess, build_profile, clean_blocks,
                        clean_tasks, default_blocks, rank, scored, screen_resume, tier_note, with_points)

app = FastAPI(title="鉴聘")
STATIC = os.path.join(os.path.dirname(__file__), "static")
db.init()
_tasks: set = set()
PUBLIC = os.getenv("JIANPIN_PUBLIC") == "1"  # 公网试用：隧道转进来的请求看着都像本机，所以人人都要访问码
ACCESS_CODE = os.getenv("JIANPIN_CODE", "")  # 简历原件和联系方式在本机：局域网里其他设备要带访问码才能进
# 投资人演示账号。演示版只需要一个固定账号，正式多用户版本再换成数据库用户体系。
DEMO_USER = os.getenv("JIANPIN_DEMO_USER", "admin")
DEMO_PASSWORD = os.getenv("JIANPIN_DEMO_PASSWORD", "jianpin2026")
DEMO_COOKIE = "jp_demo_session"
DEMO_SESSION = secrets.token_urlsafe(32)

if PUBLIC and len(ACCESS_CODE) < 16:
    raise RuntimeError("公网试用必须设置至少 16 位的访问码 JIANPIN_CODE")
# 公网试用关掉：清空全部数据、邮箱收简历（会让外人的授权码存到这台电脑，也能借它去连别的地址）
_PUBLIC_OFF = re.compile(r"^/api/all$")
TRIAL_MAX = int(os.getenv("JIANPIN_TRIAL_MAX") or 300)  # 试用账号最多测试多少份简历（上传 + 邮箱收到，删除了也算）


def _trial_left() -> int | None:
    if not PUBLIC:
        return None
    return max(0, TRIAL_MAX - int(db.settings().get("trial_used") or 0))


def _trial_use(n: int):
    if PUBLIC and n:
        db.set_settings({"trial_used": int(db.settings().get("trial_used") or 0) + n})


def _llm_msg(e) -> str:
    """不把背后用的是哪家 AI 服务露给用户。"""
    s = str(e)
    return s if "试用" in s else "AI 服务暂时不可用，请稍后重试（不扣点）"


def _public_host(host: str):
    """试用环境只允许连常见邮箱的收信服务器，不能借这台电脑去连任意地址。"""
    if PUBLIC and host not in mailbox.KNOWN_HOSTS:
        raise HTTPException(400, "试用环境只支持常见邮箱（QQ、163、126、腾讯/阿里/网易企业邮箱、飞书等），不能手动填写服务器")


@app.middleware("http")
async def _gate(request: Request, call_next):
    """本机直接用；同一 Wi-Fi 的其他设备需要访问码。发给用人部门的推荐页靠链接里的随机串，不需要。"""
    path, host = request.url.path, request.client.host if request.client else ""
    if ACCESS_CODE and (PUBLIC or host not in ("127.0.0.1", "::1")) and not path.startswith(("/r/", "/api/share/", "/static/")):
        code = request.query_params.get("code", "")
        if code and secrets.compare_digest(code.encode(), ACCESS_CODE.encode()):
            resp = RedirectResponse("/")
            resp.set_cookie("jp_code", ACCESS_CODE, httponly=True, samesite="lax" if PUBLIC else "strict", secure=PUBLIC, max_age=86400)
            return resp
        if not secrets.compare_digest(request.cookies.get("jp_code", "").encode(), ACCESS_CODE.encode()):
            return HTMLResponse("<meta charset=utf-8><body style='font:15px sans-serif;padding:80px;text-align:center'>"
                                "需要访问码。请使用电脑上启动时显示的完整地址打开。", status_code=401)
    # 演示账号登录。分享页和静态资源保持公开，业务 API 必须先登录。
    auth_path = path in ("/api/auth/login", "/api/auth/logout", "/api/auth/me")
    share_path = path.startswith(("/r/", "/api/share/"))
    if path.startswith("/api/") and not auth_path and not share_path:
        if not secrets.compare_digest(request.cookies.get(DEMO_COOKIE, "").encode(), DEMO_SESSION.encode()):
            return JSONResponse({"detail": "请先登录"}, status_code=401)
    if PUBLIC and request.method not in ("GET", "HEAD") and _PUBLIC_OFF.match(path):
        return JSONResponse({"detail": "试用环境不开放这个功能"}, status_code=403)
    resp = await call_next(request)
    if path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


class DemoLoginIn(BaseModel):
    username: str
    password: str


@app.get("/api/auth/me")
def auth_me(request: Request):
    if not secrets.compare_digest(request.cookies.get(DEMO_COOKIE, "").encode(), DEMO_SESSION.encode()):
        raise HTTPException(401, "请先登录")
    return {"username": DEMO_USER, "display_name": "投资人演示账号"}


@app.post("/api/auth/login")
def auth_login(body: DemoLoginIn, response: JSONResponse):
    if not (secrets.compare_digest(body.username.strip(), DEMO_USER)
            and secrets.compare_digest(body.password, DEMO_PASSWORD)):
        raise HTTPException(401, "账号或密码不正确")
    response = JSONResponse({"username": DEMO_USER, "display_name": "投资人演示账号"})
    response.set_cookie(DEMO_COOKIE, DEMO_SESSION, httponly=True, samesite="lax", secure=PUBLIC, max_age=12 * 3600)
    return response


@app.post("/api/auth/logout")
def auth_logout(response: JSONResponse):
    response = JSONResponse({"ok": True})
    response.delete_cookie(DEMO_COOKIE)
    return response


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def get_job(job_id: str) -> dict:
    with db.conn() as c:
        j = db.row(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
    if not j:
        raise HTTPException(404, "岗位不存在")
    return j


# ------------------------------------------------------------------ 岗位
class DraftIn(BaseModel):
    jd: str


class JobIn(DraftIn):
    draft_id: str = ""        # 先解析过的草稿；JD 没再改就直接用，不重复调用模型
    info: dict | None = None  # HR 看过、改过的职位信息字段
    grade: str = ""           # HR 在第 2 步确认的岗位级别（campus / junior / mid / mgr）


_drafts: dict = {}  # 草稿只放内存：{id: (时间, jd, 画像)}


async def _parse_jd(jd: str, keep: dict | None = None) -> dict:
    if len(jd) < 20:
        raise HTTPException(400, "JD 太短，请粘贴完整的岗位描述")
    try:
        prof = await build_profile(jd, keep)
    except LLMError as e:
        raise HTTPException(502, f"解析失败：{_llm_msg(e)}")
    if not any(not c.get("manual") for c in prof["criteria"]):
        raise HTTPException(502, "没有从 JD 中拆出要求，请检查 JD 内容")
    return prof


def _put_draft(jd: str, prof: dict) -> str:
    now = time.time()
    for k in [k for k, v in _drafts.items() if now - v[0] > 7200]:
        del _drafts[k]
    while len(_drafts) > 200:
        del _drafts[next(iter(_drafts))]
    k = db.new_id()
    _drafts[k] = (now, jd, prof)
    return k


def _get_draft(k: str, jd: str) -> dict | None:
    d = _drafts.get(k)
    return d[2] if d and d[1] == jd else None


@app.post("/api/jobs/draft")
async def job_draft(body: DraftIn):
    """粘贴整段 JD → 认出职位信息字段 + 拆出岗位要求，先给 HR 看，不建职位。"""
    jd = body.jd.strip()
    prof = await _parse_jd(jd)
    f = jdparse.fields(jd)
    labeled = jdparse._field(jd, jdparse._LABEL["title"])  # JD 里写明了「职位名称：…」就以它为准
    f["title"] = (labeled or prof.get("title") or f.get("title") or "").strip()[:60]
    prof = _derive_filters(prof, f)
    return {"draft_id": _put_draft(jd, prof), "fields": f, "profile": prof, "std": with_points(prof)}


_YRS = re.compile(r"^(?:具有|拥有|有)?(\d{1,2})(?:年及以上|年以上|\+年)(?:的)?[\u4e00-\u9fa5A-Za-z/、或和与及]{0,30}?(?:工作)?(?:经验|经历)(?:优先)?$")
_PURE_DEG = re.compile(r"^(?:学历)?\s*(?:要求)?\s*[:：]?\s*(?:全日制|统招)?\s*(大专|本科|硕士|博士)(?:及|或)?以上(?:学历)?(?:，|,)?\s*(全日制|统招)?\s*(?:学历)?$")


def _derive_filters(prof: dict, fields: dict) -> dict:
    """「本科及以上学历」这类纯学历门槛不交给 AI 判断，改成筛选条件；工作城市从 JD 带出来。HR 第 2 步能看到、建好后能改。"""
    if prof.get("filters") is not None:
        return prof
    f, keep = {}, []
    for c in prof["criteria"]:
        m = _PURE_DEG.match(re.sub(r"\s+", "", c["text"])) if c["type"] == "must" and not c.get("manual") else None
        y = _YRS.match(re.sub(r"\s+", "", c["text"])) if c["type"] == "must" and not c.get("manual") else None
        if y and "years" not in f:  # 「2 年以上 XX 经验」→ 经验要求 2 年以上（按同类工作年数判断）
            f["years"] = [[int(y.group(1)), None]]
        elif m and f.get("degree") == m.group(1):
            pass
        elif m and "degree" not in f:
            f["degree"] = m.group(1)
            if m.group(2) or re.search("全日制|统招", c["text"]):
                f["fulltime"] = True
        else:
            keep.append(c)
    if keep and any(not c.get("manual") for c in keep):
        prof["criteria"] = keep
    else:
        f.pop("degree", None); f.pop("fulltime", None); f.pop("years", None)
    city = str((fields or {}).get("city") or "").strip()
    cs = [x for x in re.split(r"[、/，,\s]+", city) if 2 <= len(x) <= 6][:5]
    if cs:
        f["cities"] = [re.sub("市$", "", x) for x in cs]
    prof["filters"] = clean_filters(f)
    return prof


@app.post("/api/jobs")
async def create_job(body: JobIn):
    jd = body.jd.strip()
    prof = _get_draft(body.draft_id, jd) or await _parse_jd(jd)
    f = {k: v for k, v in (body.info if body.info is not None else jdparse.fields(jd)).items() if k in JobInfo.model_fields and v not in ("", None)}
    title = str(f.pop("title", "") or prof["title"] or "未命名岗位").strip()[:60]
    try:
        meta = _meta(JobInfo(title=title, **(f | {"duties": jd})))
    except ValueError:
        raise HTTPException(400, "职位信息里有填错的内容，请检查人数和薪资是不是数字")
    prof["title"] = title
    if body.grade in kb.LEVELS and body.grade != prof.get("level"):
        prof["level"] = body.grade
        prof.pop("blocks", None)  # 按新级别的推荐比例配分
        for t in prof.get("tasks") or []:
            t.pop("pts", None)
        for c in prof.get("criteria") or []:
            c.pop("pts", None)
    if prof.get("filters") is None:
        prof = _derive_filters(prof, f)
    jid = db.new_id()
    with db.conn() as c:
        c.execute("INSERT INTO jobs(id,title,jd,profile,meta,created) VALUES (?,?,?,?,?,?)",
                  (jid, title, jd, db.j(prof), db.j(meta), time.time()))
    _drafts.pop(body.draft_id, None)
    db.audit(jid, "create_job", {"criteria": len(prof["criteria"])})
    return job_detail(jid)


EDU = ["不限", "大专", "本科", "硕士", "博士"]


class JobInfo(BaseModel):
    title: str
    hire_type: str = "全职"
    code: str = ""
    headcount: int = 1
    dept: str = ""
    owner: str = ""
    city: str = ""
    start: str = ""
    level: str = ""
    salary_min: float | None = None   # 千元 / 月
    salary_max: float | None = None
    duties: str = ""
    jd: str | None = None             # 岗位原文；只在编辑职位时带上


class ManualJobIn(JobInfo):
    family: str = "general"
    edu: str = "不限"
    years: int = 0
    skills: list[str] = []
    bonus: list[str] = []


def _meta(b: JobInfo) -> dict:
    d = {k: v for k, v in b.model_dump().items() if k in JobInfo.model_fields and k not in ("title", "jd")}
    d = {k: v.strip()[:2000 if k == "duties" else 60] if isinstance(v, str) else v for k, v in d.items()}
    d["headcount"] = min(max(int(d["headcount"] or 1), 1), 999)
    if d["salary_min"] and d["salary_max"] and d["salary_min"] > d["salary_max"]:
        d["salary_min"], d["salary_max"] = d["salary_max"], d["salary_min"]
    return d


def manual_criteria(b: ManualJobIn) -> list[dict]:
    """表单直接变成筛选条件，不调用模型。学历、年限是门槛；技能按填写顺序，前两条算关键。"""
    out = []
    if b.edu in EDU[1:]:
        low = EDU[EDU.index(b.edu) - 1]
        out.append(("must", 1, f"{b.edu}及以上学历", {"符合": f"最高学历为{b.edu}或更高", "部分符合": f"{b.edu}在读" if b.edu != "大专" else "大专在读",
                                             "不符合": f"最高学历为{low}或更低" if low != "不限" else "最高学历低于大专"}))
    if b.years > 0:
        out.append(("must", 1, f"{b.years} 年以上{b.title.strip()}相关工作经验",
                    {"符合": f"从事相同或相近工作累计满 {b.years} 年", "部分符合": "差距在一年以内", "不符合": "差距超过一年，或没有相关经验"}))
    clean = lambda xs: list(dict.fromkeys(x.strip()[:120] for x in xs if x.strip()))
    for i, t in enumerate(clean(b.skills)[:8]):
        out.append(("core", 3 if i < 2 else 2, t, {"符合": "工作或项目经历里写明实际用过、做过", "部分符合": "只在技能清单里列出，或做过相近内容", "不符合": "经历表明不具备"}))
    for t in clean(b.bonus)[:3]:
        out.append(("bonus", 1, t, {"符合": "简历里有明确证据", "部分符合": "有相近经历", "不符合": "没有"}))
    return [{"id": f"c{i}", "type": ty, "weight": w, "text": t, "rubric": r, **kb.manual_flag(t)} for i, (ty, w, t, r) in enumerate(out, 1)]


@app.post("/api/jobs/manual")
def create_job_manual(body: ManualJobIn):
    title = body.title.strip()[:60]
    if not title:
        raise HTTPException(400, "请填写职位名称")
    crits = manual_criteria(body)
    if not any(c["type"] == "core" and not c.get("manual") for c in crits):
        raise HTTPException(400, "请至少填写一条技能要求，AI 按它比对简历")
    duties = body.duties.strip()
    role = re.sub(r"\s+", " ", duties)[:110] if duties else f"以{title}为主要职责的工作"
    key = kb.match(f"{title}\n{duties}")
    level = "mgr" if re.search(r"经理|总监|负责人|HRD|主管.*团队", f"{title}{body.level}") else \
        "mid" if (body.years or 0) >= 3 or re.search(r"主管|资深|高级", f"{title}{body.level}") else \
        "junior" if (body.years or 0) >= 1 else "campus"
    ent = kb.entry(key, level)
    lines = [x.strip(" -•·0123456789.、）)") for x in re.split(r"[\n；;]", duties)]
    tasks = clean_tasks((ent or {}).get("tasks")) or clean_tasks([{"text": x, "weight": 2} for x in lines if len(x) >= 4][:6])
    prof = {"title": title, "family": kb.KB[key]["family"] if key else body.family if body.family in FAMILIES else "general",
            "level": level, "kb": key, "tasks": tasks, "industry": "", "role": (ent or {}).get("role") or role,
            "criteria": crits, "ignored": [], "questions": []}
    if tasks:
        prof["blocks"] = default_blocks(level)
    if ent:
        prof["ach_examples"] = ent["ach_examples"]
    prof = with_points(prof)
    jd = "\n".join([title] + (["岗位职责：", duties] if duties else []) + ["任职要求："] + [f"- {c['text']}" for c in crits])
    jid = db.new_id()
    with db.conn() as c:
        c.execute("INSERT INTO jobs(id,title,jd,profile,meta,created) VALUES (?,?,?,?,?,?)",
                  (jid, title, jd, db.j(prof), db.j(_meta(body)), time.time()))
    db.audit(jid, "create_job_manual", {"criteria": len(crits)})
    return job_detail(jid)


@app.put("/api/jobs/{job_id}/info")
def update_job_info(job_id: str, body: JobInfo):
    """改职位信息。JD 原文改了就记下「待同步」，岗位要求由 /jd/preview + /jd/apply 同步。"""
    job = get_job(job_id)
    if not body.title.strip():
        raise HTTPException(400, "请填写职位名称")
    old = job["meta"] if isinstance(job["meta"], dict) else {}
    meta, jd = _meta(body), job["jd"]
    if body.jd is not None:
        jd = body.jd.strip() or jd
        if len(jd) < 20 and jd != job["jd"]:
            raise HTTPException(400, "JD 太短，请粘贴完整的岗位描述")
        meta["duties"] = jd[:2000] if jd != job["jd"] else old.get("duties", "")
    if jd != job["jd"] or old.get("jd_pending"):
        meta["jd_pending"] = True
    with db.conn() as c:
        c.execute("UPDATE jobs SET title=?, meta=?, jd=? WHERE id=?", (body.title.strip()[:60], db.j(meta), jd, job_id))
    db.audit(job_id, "job_info", {"jd_changed": jd != job["jd"]})
    return {**job_detail(job_id), "jd_changed": jd != job["jd"]}


def _norm_text(s: str) -> str:
    return re.sub(r"[\s，,。；;、：:（）()]+", "", str(s))


def _merge_jd(old: dict, new: dict) -> tuple[dict, dict]:
    """JD 改动后的新标准 = 没变的沿用 HR 现有的（文字、类型、判断说明、编号），新增的加上，JD 里没有了的去掉。
    返回 (新画像, 差异)。分数按原来的相对大小重新分，合计 100。"""
    diff = {"add": [], "drop": [], "same": 0}
    prof = json.loads(json.dumps(old, ensure_ascii=False))
    for key, pre in (("tasks", "t"), ("criteria", "c")):
        cur = {_norm_text(x["text"]): x for x in old.get(key) or []}
        out, used = [], {x["id"] for x in old.get(key) or []}
        n = 0
        for x in new.get(key) or []:
            k = _norm_text(x["text"])
            if k in cur:
                out.append(dict(cur[k])); diff["same"] += 1
                continue
            while True:
                n += 1
                if f"{pre}{n}" not in used:
                    break
            y = {**x, "id": f"{pre}{n}"}
            used.add(y["id"])
            y.pop("pts", None)
            out.append(y)
            diff["add"].append({"kind": "task" if key == "tasks" else x["type"], "text": x["text"]})
        have = {x["id"] for x in out}
        for x in old.get(key) or []:
            if x["id"] not in have:
                diff["drop"].append({"kind": "task" if key == "tasks" else x["type"], "text": x["text"]})
        prof[key] = out
        sub = [x for x in out if key == "tasks" or (x["type"] == "core" and not x.get("manual"))]
        if any(x.get("pts") is None for x in sub):  # 有新增：先按旧分数给新项一个中间值，再由 with_points 凑满
            known = [x["pts"] for x in sub if x.get("pts") is not None]
            avg = sum(known) / len(known) if known else None
            for x in sub:
                if x.get("pts") is None and avg is not None:
                    x["pts"] = max(1, round(avg * x.get("weight", 2) / 2))
    prof["ignored"], prof["questions"] = new.get("ignored") or [], new.get("questions") or []
    if (new.get("industry") or "") != (old.get("industry") or ""):
        diff["industry"] = [old.get("industry") or "", new.get("industry") or ""]
        prof["industry"] = new.get("industry") or ""
        b = dict(prof.get("blocks") or {})
        if prof["industry"] and not b.get("ind"):
            b["ind"], b["exp"] = min(10, b.get("exp", 0)), max(0, b.get("exp", 0) - 10)
        elif not prof["industry"] and b.get("ind"):
            b["exp"], b["ind"] = b.get("exp", 0) + b["ind"], 0
        prof["blocks"] = b
    return with_points(prof), diff


@app.post("/api/jobs/{job_id}/jd/preview")
async def jd_preview(job_id: str):
    """按现在的 JD 重新拆一遍，列出和现有岗位要求的差别。不落库。"""
    job = get_job(job_id)
    new = await _parse_jd(job["jd"].strip(), job["profile"])
    prof, diff = _merge_jd(job["profile"], new)
    return {"draft_id": _put_draft(job["jd"].strip(), {"prof": prof, "base": job["version"]}), "diff": diff}


class ApplyIn(BaseModel):
    draft_id: str = ""
    skip: bool = False  # HR 看过，决定不同步


@app.post("/api/jobs/{job_id}/jd/apply")
async def jd_apply(job_id: str, body: ApplyIn):
    job = get_job(job_id)
    meta = dict(job["meta"] or {})
    meta.pop("jd_pending", None)
    if body.skip:
        with db.conn() as c:
            c.execute("UPDATE jobs SET meta=? WHERE id=?", (db.j(meta), job_id))
        db.audit(job_id, "jd_sync_skip")
        return job_detail(job_id)
    d = _get_draft(body.draft_id, job["jd"].strip())
    if not d or d.get("base") != job["version"]:
        raise HTTPException(409, "岗位要求刚刚被改过，请重新比对一次")
    with db.conn() as c:
        c.execute("UPDATE jobs SET profile=?, meta=?, version=version+1 WHERE id=?", (db.j(d["prof"]), db.j(meta), job_id))
    _drafts.pop(body.draft_id, None)
    db.audit(job_id, "jd_sync", {"criteria": len(d["prof"]["criteria"])})
    return {**job_detail(job_id), "rescreening": _requeue(job_id)}


class StatusIn(BaseModel):
    status: str  # open / closed


@app.put("/api/jobs/{job_id}/status")
def job_status(job_id: str, body: StatusIn):
    """关闭后邮箱来的简历不再自动归到这个职位。"""
    get_job(job_id)
    if body.status not in ("open", "closed"):
        raise HTTPException(400, "状态只能是 open / closed")
    with db.conn() as c:
        c.execute("UPDATE jobs SET status=? WHERE id=?", (body.status, job_id))
    db.audit(job_id, "job_status", {"status": body.status})
    return get_job(job_id)


@app.get("/api/jobs")
def list_jobs():
    with db.conn() as c:
        rows = [db.row(r) for r in c.execute("""SELECT j.id, j.title, j.created, j.status, j.meta, COUNT(r.id) n,
              SUM(r.status='done') done, SUM(r.status IN ('pending','screening')) running,
              SUM(r.status='done' AND r.stage='screen') screen, SUM(r.status='done' AND r.stage='screen' AND r.seen=0) unseen,
              SUM(r.stage='hm') hm, SUM(r.stage='interview') interview, SUM(r.stage='rejected') rejected
            FROM jobs j LEFT JOIN resumes r ON r.job_id=j.id GROUP BY j.id ORDER BY j.created DESC""")]
    return [{k: (v or 0) if k in ("done", "running", "screen", "unseen", "hm", "interview", "rejected") else v for k, v in r.items()}
            for r in rows]


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str):
    """std = 配好具体分数的标准，给界面显示；老职位没保存过分数时，算分仍按原来的比例，结果不变。"""
    j = get_job(job_id)
    with db.conn() as c:
        stale = c.execute("SELECT COUNT(*) FROM resumes WHERE job_id=? AND status='done' AND profile_version IS NOT NULL AND profile_version<>?",
                          (job_id, j["version"])).fetchone()[0]
    return {**j, "std": with_points(j["profile"]), "gaps": _gaps(job_id), "stale": stale}


def _gaps(job_id: str) -> list[dict]:
    """哪条硬性条件在已判断的简历里超过一半是「简历没写 / 待确认」——这种条件会让多数人进不了 A 档。"""
    with db.conn() as c:
        rows = [db.row(r) for r in c.execute("SELECT assessment FROM resumes WHERE job_id=? AND status='done'", (job_id,))]
    as_ = [r["assessment"] for r in rows if isinstance(r.get("assessment"), dict)]
    if len(as_) < 10:
        return []
    cnt = {}
    for a in as_:
        for t in set((a.get("must_unknown") or []) + (a.get("must_verify") or [])):
            cnt[t] = cnt.get(t, 0) + 1
        for t in a.get("filter_unknown") or []:
            k = t.split("（")[0]
            cnt[k] = cnt.get(k, 0) + 1
    return [{"text": t, "n": n, "total": len(as_)} for t, n in sorted(cnt.items(), key=lambda x: -x[1]) if n * 10 >= len(as_) * 4]


class StandardIn(BaseModel):
    role: str = ""
    industry: str = ""
    level: str = ""
    family: str = ""
    blocks: dict          # 不拆小项的分数：ach / ind / edu（旧职位还有 exp）
    tasks: list[dict] = []
    criteria: list[dict]
    filters: dict | None = None   # 筛选条件（学历、年限、年龄、性别、城市、薪资）
    lines: dict | None = None     # A / B 档线，单位：分


def _ids(xs: list[dict], pre: str) -> list[dict]:
    """保留原编号（纠正记录按编号挂着），新加的用没用过的号。"""
    used, n = set(), 0
    for x in xs:
        if not re.fullmatch(rf"{pre}\d+", str(x.get("id") or "")) or x["id"] in used:
            x["id"] = ""
        else:
            used.add(x["id"])
    for x in xs:
        while not x["id"]:
            n += 1
            if f"{pre}{n}" not in used:
                x["id"] = f"{pre}{n}"
                used.add(x["id"])
    return xs


def _pts(x) -> int:
    try:
        return max(0, min(100, int(round(float(x or 0)))))
    except (TypeError, ValueError):
        return 0


def _build_std(job: dict, body: "StandardIn") -> dict:
    """把界面上的整套岗位要求整理成画像；分数不等于 100 等错误直接报给 HR。"""
    old = job["profile"]
    v2 = bool(old.get("tasks"))
    kept = {c["text"] for c in old["criteria"] if c.get("manual")}
    crits, seen = [], set()
    for c in body.criteria:
        text = str(c.get("text", "")).strip()[:200]
        if not text or text in seen:
            continue
        seen.add(text)
        ty = c.get("type") if c.get("type") in TYPES else "core"
        flag = kb.manual_flag(text, text in kept)
        rub = c.get("rubric") if isinstance(c.get("rubric"), dict) else {}
        y = {"id": c.get("id") or "", "text": text, "type": ty, "weight": max(1, min(3, _pts(c.get("weight")) or 2)) if ty == "core" else 1,
             "rubric": {k: str(v).strip()[:300] for k, v in rub.items() if k in VERDICTS and str(v).strip()}, **flag}
        if ty == "core" and not flag:
            y["pts"] = _pts(c.get("pts"))
        if ty == "must" and c.get("slot") in ("edu", "exp", "cert"):
            y["slot"] = c["slot"]
        crits.append(y)
    crits = _ids(crits, "c")
    if not any(not c.get("manual") for c in crits):
        raise HTTPException(400, "至少保留一条岗位要求")
    tasks, seen = [], set()
    for t in body.tasks[:8] if v2 else []:
        text = str(t.get("text", "")).strip()[:80]
        if text and text not in seen:
            seen.add(text)
            tasks.append({"id": t.get("id") or "", "text": text, "weight": max(1, min(3, _pts(t.get("weight")) or 2)), "pts": _pts(t.get("pts"))})
    tasks = _ids(tasks, "t")
    if v2 and not tasks:
        raise HTTPException(400, "至少保留一项主要工作")
    ind = body.industry.strip()[:40] if v2 else ""
    b = {"ach": _pts(body.blocks.get("ach")), "skill": sum(c["pts"] for c in scored(crits))}
    if v2:
        b |= {"exp": sum(t["pts"] for t in tasks), "ind": _pts(body.blocks.get("ind")) if ind else 0, "edu": _pts(body.blocks.get("edu"))}
    else:
        b["exp"] = _pts(body.blocks.get("exp"))
    b = {k: b[k] for k in (KEYS5 if v2 else KEYS3)}
    if sum(b.values()) != 100:
        raise HTTPException(400, f"所有分数加起来要等于 100，现在是 {sum(b.values())}")
    if v2 and not b["exp"]:
        raise HTTPException(400, "主要工作的分数不能都是 0")
    prof = {**old, "criteria": crits, "blocks": b}
    if v2:
        prof |= {"tasks": tasks, "industry": ind}
    if body.role.strip():
        prof["role"] = body.role.strip()[:120]
    if body.level in kb.LEVELS:
        prof["level"] = body.level
    if body.family in FAMILIES:
        prof["family"] = body.family
    if body.filters is not None:
        prof["filters"] = clean_filters(body.filters)
    if body.lines is not None:
        ln = clean_lines(body.lines)
        if not ln:
            raise HTTPException(400, "A 档线要高于 B 档线，都在 1–100 分之间")
        prof["lines"] = ln
    return prof


@app.put("/api/jobs/{job_id}/standard")
async def save_standard(job_id: str, body: StandardIn):
    """保存整套岗位要求：所有分数加起来必须 100。只改分数 / 筛选条件 / 档位线 → 免费重新分档；
    改了要求内容 → 已有简历自动重新判断（按点计费，和手动重新判断一样）。"""
    job = get_job(job_id)
    old = job["profile"]
    prof = _build_std(job, body)
    crits = prof["criteria"]
    b = prof["blocks"]
    sig = lambda p: ([(c["id"], c["type"], c["text"], c.get("rubric") or {}) for c in p["criteria"]],
                     [(t["id"], t["text"]) for t in p.get("tasks") or []], p.get("role") or "", p.get("industry") or "")
    if sig(prof) != sig(old):
        with db.conn() as c:
            c.execute("UPDATE jobs SET profile=?, version=version+1 WHERE id=?", (db.j(prof), job_id))
        db.audit(job_id, "edit_criteria", {"n": len(crits)})
        return {**job_detail(job_id), "changed": "content", "reassessed": 0, "rescreening": _requeue(job_id)}
    n = _reassess(job_id, prof)
    db.audit(job_id, "edit_points", {"blocks": b, "reassessed": n})
    return {**job_detail(job_id), "changed": "points", "reassessed": n}



@app.post("/api/jobs/{job_id}/standard/preview")
def preview_standard(job_id: str, body: StandardIn):
    """不保存，算一下按界面上现在的分数、档位线、筛选条件，已判断的简历各档多少人。不调用模型、不扣点。"""
    job = get_job(job_id)
    try:
        prof = _build_std(job, body)
    except HTTPException as e:
        return {"ok": False, "msg": e.detail}
    with db.conn() as c:
        rows = [db.row(r) for r in c.execute("SELECT result,info,profile_version FROM resumes WHERE job_id=? AND status='done'", (job_id,))]
    n = {"A": 0, "B": 0, "C": 0}
    stale = totals = 0
    hist = [0] * 10
    for r in rows:
        if not r["result"] or r["profile_version"] != job["version"]:
            stale += 1
            continue
        a = assess(prof["criteria"], r["result"], prof, r.get("info"))
        n[a["tier"]] += 1
        if a.get("total") is not None:
            totals += 1
            hist[min(9, int(a["total"] * 10))] += 1
    return {"ok": True, "tiers": n, "stale": stale, "hist": hist, "scored": totals}


class CriteriaIn(BaseModel):
    criteria: list[dict]
    role: str | None = None
    tasks: list[dict] | None = None
    industry: str | None = None


@app.put("/api/jobs/{job_id}/criteria")
async def update_criteria(job_id: str, body: CriteriaIn):
    job = get_job(job_id)
    kept = {c["text"] for c in job["profile"]["criteria"] if c.get("manual")}
    crits = []
    for i, c in enumerate(body.criteria, 1):
        text = str(c.get("text", "")).strip()
        if not text:
            continue
        crits.append({"id": c.get("id") or f"c{i}", "text": text,
                      "type": c.get("type") if c.get("type") in TYPES else "core",
                      "weight": max(1, min(3, int(c.get("weight") or 2))) if c.get("type") == "core" else 1,
                      "rubric": c.get("rubric") or {},
                      **kb.manual_flag(text, text in kept)})
    ids = [c["id"] for c in crits]
    if len(set(ids)) != len(ids):  # 新加的条件 id 冲突时重排
        for i, c in enumerate(crits, 1):
            c["id"] = f"c{i}"
    prof = job["profile"]
    prof["criteria"] = crits
    if body.role is not None and body.role.strip():
        prof["role"] = body.role.strip()[:120]
    if body.tasks is not None:
        prof["tasks"] = clean_tasks(body.tasks)
        if prof["tasks"] and not any(k in (prof.get("blocks") or {}) for k in ("ind", "edu")):
            prof["blocks"] = default_blocks(prof.get("level") or "mid", prof.get("industry") or "")
    if body.industry is not None:
        prof["industry"] = body.industry.strip()[:40]
    with db.conn() as c:
        c.execute("UPDATE jobs SET profile=?, version=version+1 WHERE id=?", (db.j(prof), job_id))
    db.audit(job_id, "edit_criteria", {"n": len(crits)})
    n = _requeue(job_id)
    return {**get_job(job_id), "rescreening": n}


class BlocksIn(BaseModel):
    family: str = "general"
    level: str = ""
    blocks: dict


@app.put("/api/jobs/{job_id}/blocks")
def update_blocks(job_id: str, body: BlocksIn):
    """改三块占比：只重新计算已有结果的分档，不调用模型、不扣点、不升标准版本。"""
    job = get_job(job_id)
    b = clean_blocks(body.blocks)
    if not b:
        raise HTTPException(400, "各块占比加起来要等于 100")
    prof = job["profile"]
    if body.level in kb.LEVELS:
        prof["level"] = body.level
    prof["family"] = body.family if body.family in FAMILIES else "general"
    prof["blocks"] = b
    n = _reassess(job_id, prof)
    db.audit(job_id, "edit_blocks", {"blocks": b, "reassessed": n})
    return {**get_job(job_id), "reassessed": n}


def _reassess(job_id: str, prof: dict) -> int:
    with db.conn() as c:
        c.execute("UPDATE jobs SET profile=? WHERE id=?", (db.j(prof), job_id))
        rows = [db.row(r) for r in c.execute("SELECT id,result,info,profile_version FROM resumes WHERE job_id=? AND status='done'", (job_id,))]
        ver = c.execute("SELECT version FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
        n = 0
        for r in rows:
            if r["result"] and r["profile_version"] == ver:
                c.execute("UPDATE resumes SET assessment=? WHERE id=?", (db.j(assess(prof["criteria"], r["result"], prof, r.get("info"))), r["id"]))
                n += 1
    return n


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    with db.conn() as c:
        rids = [r[0] for r in c.execute("SELECT id FROM resumes WHERE job_id=?", (job_id,))]
        for t in ("resumes", "hr_labels", "ledger", "audit", "shares"):
            c.execute(f"DELETE FROM {t} WHERE job_id=?", (job_id,))
        c.execute("DELETE FROM jobs WHERE id=?", (job_id,))
    for rid in rids:
        files.remove(rid)
    return {"ok": True}


@app.delete("/api/all")
def delete_all():
    with db.conn() as c:
        for t in ("resumes", "hr_labels", "ledger", "audit", "jobs", "mail_seen", "mailbox", "mailboxes", "shares", "notices", "settings"):
            c.execute(f"DELETE FROM {t}")
        c.execute("VACUUM")
    files.remove_all()
    clear_cache()  # 缓存里有脱敏简历文本，一并删除
    return {"ok": True}


# ------------------------------------------------------------------ 简历
def _carry_confirm(old, new: dict, crit: list[dict]):
    """重新判断时，HR 已经问过候选人的「必须满足」不能被 AI 的结果冲掉（要求文字没变才保留）。"""
    text = {c["id"]: c["text"] for c in crit}
    was = {x["id"]: x for x in (old or {}).get("results") or [] if x.get("confirmed")} if isinstance(old, dict) else {}
    for x in new.get("results") or []:
        o = was.get(x["id"])
        if o and o["confirmed"].get("text") == text.get(x["id"]):
            x["confirmed"] = {**o["confirmed"], "ai": x["verdict"]}
            x["verdict"] = o["verdict"]


class ConfirmIn(BaseModel):
    criterion_id: str
    ok: bool | None = None  # True 满足 / False 不满足 / None 撤销


async def _screen_one(job_id: str, rid: str):
    job = get_job(job_id)
    with db.conn() as c:
        r = db.row(c.execute("SELECT * FROM resumes WHERE id=?", (rid,)).fetchone())
        c.execute("UPDATE resumes SET status='screening', error=NULL WHERE id=?", (rid,))
    prof = job["profile"]
    crit = prof["criteria"]
    try:
        if parse._garbled(r["text"] or ""):  # 以前读成乱码的：没有内容可判断，不送模型、不扣点
            raise ValueError(parse.UNREADABLE)
        out = await screen_resume(crit, r["text"], job.get("calibration"), prof.get("role") or job["title"], prof)
        _carry_confirm(r["result"], out, crit)
        a = assess(crit, out, prof, r.get("info"))
        with db.conn() as c:
            c.execute("UPDATE resumes SET status='done', result=?, assessment=?, profile_version=? WHERE id=?",
                      (db.j(out), db.j(a), job["version"], rid))
        db.charge(f"screen:{rid}:v{job['version']}:{len(_cal(job.get('calibration')))}", job_id, rid, "screen")
    except Exception as e:  # 失败不扣点
        with db.conn() as c:
            c.execute("UPDATE resumes SET status='failed', error=? WHERE id=?", ((_llm_msg(e) if isinstance(e, LLMError) else str(e))[:300], rid))


async def _ingest(job_id: str | None, items: list[tuple[str, bytes]], source: str = "upload",
                  mails: list[dict] | None = None) -> list[dict]:
    """存原件 → 解析 → 提取姓名等给 HR 看 → 脱敏文本给模型。有岗位的排队初筛；job_id 为空时进「待分配」，不初筛、不扣点。"""
    with db.conn() as c:
        seq = c.execute("SELECT COALESCE(MAX(seq),0) FROM resumes WHERE job_id IS ?", (job_id,)).fetchone()[0]
    out = []
    for i, (filename, data) in enumerate(items):
        rid = db.new_id()
        seq += 1
        mail = mails[i] if mails else {}
        info = {}
        try:
            await asyncio.to_thread(files.save, rid, filename, data)
            text, how = await asyncio.to_thread(extract_text, filename, data)
            info = extract_info(text, filename)
            red, hidden = redact(text, filename)
            status, err = ("pending" if job_id else "inbox"), None
            if job_id:
                db.charge(f"parse:{rid}", job_id, rid, "parse", {"how": how})
        except Exception as e:
            red, hidden, how, status, err = "", [], "", "failed", str(e)
        now = time.time()
        with db.conn() as c:
            c.execute("INSERT INTO resumes(id,job_id,seq,filename,how,text,hidden,status,error,created,stage,stage_at,source,"
                      "mail_subject,info,channel,mailbox_id,mail_from) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, job_id, seq, filename, how, red, db.j(hidden), status, err, now, "screen", now, source,
                       mail.get("subject"), db.j(info), mail.get("channel") or "", mail.get("mailbox_id"), mail.get("sender")))
        out.append({"id": rid, "filename": filename, "status": status, "error": err})
        if status == "pending":
            _spawn(_screen_one(job_id, rid))
    return out


_PARSE = asyncio.Semaphore(int(os.getenv("PARSE_CONCURRENCY") or 3))  # 解析（含图片识别）占电脑资源，同时最多几份


async def _parse_then_screen(job_id: str, rid: str, filename: str):
    """手动上传：原件已经存好、先返回；这里在后台排队解析，解析完接着初筛。"""
    async with _PARSE:
        try:
            p = files.orig(rid)
            if not p:
                raise ValueError("原件丢失，请重新上传")
            data = await asyncio.to_thread(lambda: open(p, "rb").read())
            text, how = await asyncio.to_thread(extract_text, filename, data)
            info = extract_info(text, filename)
            red, hidden = redact(text, filename)
            with db.conn() as c:
                n = c.execute("UPDATE resumes SET how=?, text=?, hidden=?, info=? WHERE id=? AND status='pending'",
                              (how, red, db.j(hidden), db.j(info), rid)).rowcount
            if not n:  # 解析期间被删除或移走
                return
            db.charge(f"parse:{rid}", job_id, rid, "parse", {"how": how})
        except Exception as e:
            with db.conn() as c:
                c.execute("UPDATE resumes SET status='failed', error=? WHERE id=?", (str(e)[:300], rid))
            return
    await _screen_one(job_id, rid)


def _store(job_id: str, items: list[tuple[str, bytes]]) -> list[dict]:
    """只存原件、记一条「排队中」，不在请求里解析，所以一大批也能很快传完。同一职位内容相同的文件只收一次。"""
    out = []
    with db.conn() as c:
        seq = c.execute("SELECT COALESCE(MAX(seq),0) FROM resumes WHERE job_id=?", (job_id,)).fetchone()[0]
        seen = {s for (s,) in c.execute("SELECT sha FROM resumes WHERE job_id=? AND sha IS NOT NULL", (job_id,))}
    for filename, data in items:
        sha = hashlib.sha256(data).hexdigest()
        if sha in seen:
            out.append({"filename": filename, "status": "duplicate"})
            continue
        seen.add(sha)
        rid, now = db.new_id(), time.time()
        seq += 1
        files.save(rid, filename, data)
        with db.conn() as c:
            c.execute("INSERT INTO resumes(id,job_id,seq,filename,how,text,hidden,status,created,stage,stage_at,source,info,channel,sha) "
                      "VALUES (?,?,?,?,'','','[]','pending',?,'screen',?,'upload','{}','',?)",
                      (rid, job_id, seq, filename, now, now, sha))
        out.append({"id": rid, "filename": filename, "status": "pending"})
    return out


@app.post("/api/jobs/{job_id}/resumes")
async def upload(job_id: str, files: list[UploadFile] = File(...)):
    get_job(job_id)
    if PUBLIC and (len(files) > 30 or any((f.size or 0) > 10 * 2**20 for f in files)):
        raise HTTPException(400, "试用环境一次最多传 30 份，每份不超过 10 MB")
    left = _trial_left()
    if left is not None and len(files) > left:
        raise HTTPException(400, f"试用账号最多测试 {TRIAL_MAX} 份简历，还能传 {left} 份" if left else f"试用账号的 {TRIAL_MAX} 份简历额度已用完")
    items = [(f.filename or "简历", await f.read()) for f in files]
    out = await asyncio.to_thread(_store, job_id, items)
    _trial_use(sum(x["status"] == "pending" for x in out))
    for x in out:
        if x["status"] == "pending":
            _spawn(_parse_then_screen(job_id, x["id"], x["filename"]))
    db.audit(job_id, "upload", {"n": len(files), "dup": sum(x["status"] == "duplicate" for x in out)})
    return out


# ------------------------------------------------------------------ 待分配简历
@app.get("/api/inbox")
def inbox():
    with db.conn() as c:
        rs = [db.row(r) for r in c.execute(
            "SELECT id,filename,how,status,error,created,source,mail_subject,info,channel,mail_from "
            "FROM resumes WHERE job_id IS NULL ORDER BY created DESC")]
    return rs


class AssignIn(BaseModel):
    ids: list[str]
    job_id: str


@app.post("/api/inbox/assign")
async def inbox_assign(body: AssignIn):
    get_job(body.job_id)
    with db.conn() as c:
        seq = c.execute("SELECT COALESCE(MAX(seq),0) FROM resumes WHERE job_id=?", (body.job_id,)).fetchone()[0]
        ids = [r[0] for r in c.execute(f"SELECT id FROM resumes WHERE job_id IS NULL AND status='inbox' AND id IN "
                                       f"({','.join('?' * len(body.ids))})", body.ids)] if body.ids else []
        for rid in ids:
            seq += 1
            c.execute("UPDATE resumes SET job_id=?, seq=?, status='pending', stage='screen', stage_at=? WHERE id=?",
                      (body.job_id, seq, time.time(), rid))
    for rid in ids:
        db.charge(f"parse:{rid}", body.job_id, rid, "parse", {"how": "inbox"})
        _spawn(_screen_one(body.job_id, rid))
    db.audit(body.job_id, "inbox_assign", {"n": len(ids)})
    return {"n": len(ids)}


class IdsIn(BaseModel):
    ids: list[str]


@app.post("/api/inbox/discard")
def inbox_discard(body: IdsIn):
    """不是简历或不需要的，直接删除（只删待分配里的）。"""
    with db.conn() as c:
        ids = [i for i in body.ids if c.execute("DELETE FROM resumes WHERE job_id IS NULL AND id=?", (i,)).rowcount]
    for i in ids:
        files.remove(i)
    n = len(ids)
    db.audit(None, "inbox_discard", {"n": n})
    return {"n": n}


# ------------------------------------------------------------------ 邮箱收简历
class MailboxIn(BaseModel):
    user: str
    password: str = ""
    provider: str = ""
    host: str = ""
    port: int = 993


class MailboxEdit(BaseModel):
    password: str = ""   # 留空 = 沿用已保存的授权码
    host: str = ""
    port: int | None = None
    enabled: bool | None = None


def _mailboxes(only_enabled: bool = False) -> list[dict]:
    with db.conn() as c:
        return [db.row(r) for r in c.execute("SELECT * FROM mailboxes" + (" WHERE enabled=1" if only_enabled else "") + " ORDER BY created")]


def _mailbox(mid: str) -> dict:
    m = next((x for x in _mailboxes() if x["id"] == mid), None)
    if not m:
        raise HTTPException(404, "这个邮箱已经解绑了")
    return m


def _mb_out(m: dict, n: int = 0) -> dict:
    prov = m["provider"] or next((p["k"] for p in mailbox.PROVIDERS if p["host"] and p["host"] == m["host"]), "other")
    return {k: m[k] for k in ("id", "user", "host", "port", "last_check", "last_error")} | \
        {"provider": prov, "provider_name": next((p["name"] for p in mailbox.PROVIDERS if p["k"] == prov), "其他邮箱"),
         "enabled": bool(m["enabled"]), "received": n}


class MailTestIn(BaseModel):
    subject: str = ""
    sender: str = ""


@app.post("/api/mail/test")
def mail_test(body: MailTestIn):
    """HR 粘一封招聘网站邮件的标题和发件人，看系统能不能认出网站、会放进哪个职位。"""
    with db.conn() as c:
        jobs = [db.row(r) for r in c.execute("SELECT id,title,mail_keywords FROM jobs WHERE status IS NOT 'closed'")]
    ch = mailbox.channel_of(body.sender, body.subject)
    jid = route_subject(body.subject, jobs)
    return {"channel": mailbox.CHANNEL_NAME.get(ch, ""), "job": next((j["title"] for j in jobs if j["id"] == jid), ""), "job_id": jid or ""}


@app.get("/api/mail/meta")
def mail_meta():
    """可接入的邮箱类型、能认出的招聘渠道（附已收到的份数）。"""
    with db.conn() as c:
        n = dict(c.execute("SELECT channel, COUNT(*) FROM resumes WHERE source='mail' GROUP BY channel").fetchall())
    return {"providers": [{k: p[k] for k in ("k", "name", "host", "domains", "how")} for p in mailbox.PROVIDERS],
            "channels": [{"k": c["k"], "name": c["name"], "domains": c["domains"], "n": n.get(c["k"], 0)} for c in mailbox.CHANNELS]}


@app.get("/api/mailboxes")
def list_mailboxes():
    with db.conn() as c:
        n = dict(c.execute("SELECT mailbox_id, COUNT(*) FROM resumes WHERE mailbox_id IS NOT NULL GROUP BY mailbox_id").fetchall())
    return [_mb_out(m, n.get(m["id"], 0)) for m in _mailboxes()]


class UserIn(BaseModel):
    user: str


@app.post("/api/mailboxes/detect")
async def detect_mailbox(body: UserIn):
    return await asyncio.to_thread(mailbox.detect, body.user)


async def _try_login(host: str, port: int, user: str, pw: str):
    """先真登录一次、打开收件箱，确认能用才保存。"""
    try:
        m = await asyncio.to_thread(mailbox.connect, host, port, user, pw)
        try:
            m.logout()
        except Exception:
            pass
    except mailbox.MailError as e:
        raise HTTPException(400, str(e))


@app.post("/api/mailboxes")
async def add_mailbox(body: MailboxIn):
    user = body.user.strip().lower()
    pw = re.sub(r"\s+", "", body.password)
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", user):
        raise HTTPException(400, "请填写完整的邮箱地址")
    if not pw:
        raise HTTPException(400, "请填写邮箱授权码")
    if any(m["user"].lower() == user for m in _mailboxes()):
        raise HTTPException(409, "这个邮箱已经绑定过了，可以在列表里点「编辑」更换授权码")
    d = await asyncio.to_thread(mailbox.detect, user)
    if d["error"]:
        raise HTTPException(400, d["error"])
    # 地址能认出来就以地址为准；认不出来（企业域名）才用 HR 选的类型
    chosen = next((p for p in mailbox.PROVIDERS if p["k"] == body.provider), None)
    prov = d["provider"] or (chosen["k"] if chosen else "other")
    host = body.host.strip() or d["host"] or (chosen["host"] if chosen else "")
    if not host:
        raise HTTPException(400, "没认出这个邮箱的服务器地址，请选择邮箱类型，或手动填写服务器")
    _public_host(host)
    port = 993 if PUBLIC else body.port
    await _try_login(host, port, user, pw)
    mid = db.new_id()
    with db.conn() as c:
        c.execute("INSERT INTO mailboxes(id,provider,host,port,user,password,enabled,created) VALUES (?,?,?,?,?,?,1,?)",
                  (mid, prov, host, port, user, pw, time.time()))
    db.audit(None, "mailbox_add", {"user": user, "host": host})
    return _mb_out(_mailbox(mid))


@app.put("/api/mailboxes/{mid}")
async def edit_mailbox(mid: str, body: MailboxEdit):
    m = _mailbox(mid)
    pw = re.sub(r"\s+", "", body.password) or m["password"]
    host, port = body.host.strip() or m["host"], body.port or m["port"]
    _public_host(host)
    port = 993 if PUBLIC else port
    if host != m["host"] and not body.password.strip():
        raise HTTPException(400, "换服务器地址时请重新填写授权码")  # 不把已保存的授权码发给新地址
    login = (pw, host, port) != (m["password"], m["host"], m["port"])
    if login:
        await _try_login(host, port, m["user"], pw)
    with db.conn() as c:
        c.execute("UPDATE mailboxes SET password=?, host=?, port=?, enabled=? WHERE id=?",
                  (pw, host, port, int(m["enabled"] if body.enabled is None else body.enabled), mid))
        if login:
            c.execute("UPDATE mailboxes SET last_error=NULL WHERE id=?", (mid,))
        if host != m["host"]:
            c.execute("UPDATE mailboxes SET last_uid=0, uidvalidity=0 WHERE id=?", (mid,))
    db.audit(None, "mailbox_edit", {"user": m["user"]})
    return _mb_out(_mailbox(mid))


@app.delete("/api/mailboxes/{mid}")
def delete_mailbox(mid: str):
    m = _mailbox(mid)
    with db.conn() as c:
        c.execute("DELETE FROM mailboxes WHERE id=?", (mid,))
    db.audit(None, "mailbox_delete", {"user": m["user"]})
    return {"ok": True}


def _norm(s: str) -> str:
    return mailbox.norm(s)


def _job_keywords(job: dict) -> list[str]:
    """岗位用来匹配邮件主题的词：HR 填的关键词优先，否则用岗位名（去掉括号里的方向说明）。"""
    kws = [k for k in re.split(r"[,，;；\s]+", job.get("mail_keywords") or "") if k]
    return kws or [re.sub(r"[（(].*?[）)]", "", job["title"]).strip()]


def route_subject(subject: str, jobs: list[dict]) -> str | None:
    """按邮件主题把简历归到岗位：命中关键词最长的岗位；没有命中或两个岗位打平 → None（待分配）。"""
    s, best, best_len, tie = _norm(subject), None, 0, False
    for j in jobs:
        for k in _job_keywords(j):
            k = _norm(k)
            if len(k) >= 2 and k in s:
                if len(k) > best_len:
                    best, best_len, tie = j["id"], len(k), False
                elif len(k) == best_len and j["id"] != best:
                    tie = True
    return None if tie else best


_sync_lock = asyncio.Lock()


async def _sync_box(m: dict, days: int = 0) -> dict:
    """收一个邮箱。days>0 = 回头导入最近 N 天（靠内容去重）；否则只看上次之后的新邮件。"""
    tot = {"scanned": 0, "matched": 0, "found": 0, "duplicate": 0, "new": 0, "failed": 0, "inbox": 0, "capped": 0}
    per_job: dict = {}
    after, uv, first = (0 if days else m["last_uid"] or 0), m["uidvalidity"] or 0, True
    for _ in range(6):  # 一轮最多 500 封，最多连收 6 轮
        with db.conn() as c:
            jobs = [db.row(r) for r in c.execute("SELECT id,title,mail_keywords FROM jobs WHERE status IS NOT 'closed'")]
        words = mailbox.RESUME_WORDS + [k for j in jobs for k in _job_keywords(j)]
        r = await asyncio.to_thread(mailbox.fetch, m["host"], m["port"], m["user"], m["password"], words, days or 7, after, uv)
        # 同一份文件（内容相同）只收一次：重复投递、转发、多个邮箱都收到，都不会重复扣点
        with db.conn() as c:
            seen = {k for (k,) in c.execute("SELECT key FROM mail_seen")}
            used = dict(c.execute("SELECT job_id, COUNT(*) FROM resumes WHERE source='mail' AND created>? "
                                  "AND job_id IS NOT NULL GROUP BY job_id", (time.time() - 86400,)).fetchall())
        cap = int(db.settings()["daily_cap"] or 0)
        left = _trial_left()
        groups: dict = {}
        for f in r["files"]:
            if f["key"] in seen:
                tot["duplicate"] += 1
                continue
            if left is not None:
                if left <= 0:
                    tot["capped"] += 1
                    continue
                left -= 1
                _trial_use(1)
            seen.add(f["key"])
            jid = route_subject(f["subject"], jobs)
            if jid and cap and used.get(jid, 0) >= cap:  # 超过每日自动初筛上限 → 先放待分配，避免意外花费
                jid, tot["capped"] = None, tot["capped"] + 1
            if jid:
                used[jid] = used.get(jid, 0) + 1
            groups.setdefault(jid, []).append(f | {"mailbox_id": m["id"]})
        for jid, fs in groups.items():
            out = await _ingest(jid, [(f["filename"], f["data"]) for f in fs], "mail", fs)
            good = sum(x["status"] != "failed" for x in out)
            tot["failed"] += len(out) - good
            per_job[jid] = per_job.get(jid, 0) + good
            with db.conn() as c:  # 入库一组记一组，中途断了也不会重复收
                c.executemany("INSERT OR IGNORE INTO mail_seen(job_id,key,created) VALUES ('*',?,?)", [(f["key"], time.time()) for f in fs])
        for k in ("scanned", "matched"):
            tot[k] += r[k]
        tot["found"] += len(r["files"])
        with db.conn() as c:
            reset = bool(uv and r["uidvalidity"] and uv != r["uidvalidity"])
            c.execute("UPDATE mailboxes SET last_check=?, last_uid=" + ("?" if reset and first else "MAX(COALESCE(last_uid,0),?)") +
                      ", uidvalidity=?, last_error=NULL WHERE id=?", (time.time(), r["max_uid"], r["uidvalidity"] or uv, m["id"]))
        after, uv, first = r["max_uid"], r["uidvalidity"] or uv, False
        if not r["more"]:
            break
    tot["new"], tot["inbox"] = sum(per_job.values()), per_job.get(None, 0)
    return tot | {"per_job": per_job}


async def sync_mail(manual: bool = False, mid: str = "", days: int = 0) -> dict:
    """收全部已启用的邮箱（或指定的一个）。一个邮箱出错不影响其他邮箱。"""
    boxes = [_mailbox(mid)] if mid else _mailboxes(True)
    if not boxes:
        raise HTTPException(400, "还没有绑定收简历的邮箱")
    keys = ("scanned", "matched", "found", "duplicate", "new", "failed", "inbox", "capped")
    res = dict.fromkeys(keys, 0)
    per_job, errors = {}, []
    async with _sync_lock:
        for b in boxes:
            m = next((x for x in _mailboxes() if x["id"] == b["id"]), None)  # 等锁期间可能已被解绑或换了授权码
            if not m:
                continue
            try:
                r = await _sync_box(m, days)
            except Exception as e:
                msg = str(e) if isinstance(e, mailbox.MailError) else f"收取时出错（{type(e).__name__}），下次会自动重试"
                with db.conn() as c:
                    c.execute("UPDATE mailboxes SET last_error=? WHERE id=?", (msg, m["id"]))
                if m["last_error"] != msg:  # 同样的错误只提醒一次
                    db.notify("error", f"{m['user']} 连接失败：{msg}", "#/settings/mail")
                errors.append({"user": m["user"], "error": msg})
                continue
            for k in keys:
                res[k] += r[k]
            for j, n in r["per_job"].items():
                per_job[j] = per_job.get(j, 0) + n
    if errors and len(errors) == len(boxes):
        raise HTTPException(400, "；".join(f"{e['user']}：{e['error']}" for e in errors))
    with db.conn() as c:
        titles = dict(c.execute("SELECT id, title FROM jobs").fetchall())
    if res["new"]:
        parts = [f"{titles.get(j, '已删除的职位')} {n} 份" for j, n in per_job.items() if j and n]
        if per_job.get(None):
            parts.append(f"待分配 {per_job[None]} 份")
        db.notify("mail", f"邮箱收到 {res['new']} 份新简历：" + "，".join(parts),
                  "#/resumes?tab=inbox" if per_job.get(None) and len(parts) == 1 else "#/resumes")
    res |= {"errors": errors, "jobs": [{"id": j, "title": titles.get(j, ""), "n": n} for j, n in per_job.items() if j]}
    db.audit(None, "mail_sync", {k: v for k, v in res.items() if k != "errors"} | {"manual": manual, "errors": len(errors)})
    return res


class SyncIn(BaseModel):
    id: str = ""
    days: int = 0


@app.post("/api/mail/sync")
async def mail_sync(body: SyncIn | None = None):
    b = body or SyncIn()
    return await sync_mail(True, b.id, min(max(b.days, 0), 90))


async def _mail_loop():
    """后台定时收简历：间隔和开关在「设置」里改，改了下一轮生效。"""
    while True:
        s = db.settings()
        await asyncio.sleep(max(5, int(s["interval_min"] or 15)) * 60)
        if db.settings()["auto_fetch"] == "1" and _mailboxes(True):
            try:
                await sync_mail()
            except Exception:
                pass  # 错误已写进通知和 mailboxes.last_error


@app.on_event("startup")
async def _resume_unfinished():
    """服务重启时，上次没跑完的简历（排队中/比对中）自动接着判断，不会一直卡在「比对中」。"""
    with db.conn() as c:
        todo = c.execute("SELECT job_id, id FROM resumes WHERE status IN ('pending','screening') AND text<>''"
                         " AND job_id IN (SELECT id FROM jobs)").fetchall()
    for job_id, rid in todo:
        _spawn(_screen_one(job_id, rid))
    with db.conn() as c:  # 已存原件、还没解析完的（上次传完就关了服务）
        unparsed = c.execute("SELECT job_id, id, filename FROM resumes WHERE status IN ('pending','screening') AND text=''"
                             " AND job_id IN (SELECT id FROM jobs) ORDER BY created").fetchall()
    for job_id, rid, fn in unparsed:
        with db.conn() as c:
            c.execute("UPDATE resumes SET status='pending' WHERE id=?", (rid,))
        _spawn(_parse_then_screen(job_id, rid, fn))
    if os.getenv("JIANPIN_NO_MAIL_LOOP") != "1":
        _spawn(_mail_loop())


# ------------------------------------------------------------------ 招聘阶段
STAGES = {"screen": "初筛", "hm": "用人部门筛选", "interview": "面试库", "rejected": "未入选"}
REJECT_REASONS = ["必须满足的没达到", "经验不足", "方向不匹配", "薪资期望不符", "候选人放弃", "用人部门不通过", "其他"]


class StageIn(BaseModel):
    ids: list[str]
    stage: str
    reason: str = ""


@app.post("/api/stage")
def set_stage(body: StageIn):
    """推进 / 淘汰 / 恢复。淘汰必须写原因；恢复 = 回到初筛。"""
    if body.stage not in STAGES:
        raise HTTPException(400, "未知阶段")
    if body.stage == "rejected" and not body.reason.strip():
        raise HTTPException(400, "请选择淘汰原因")
    with db.conn() as c:
        rows = [db.row(r) for r in c.execute(f"SELECT id, job_id FROM resumes WHERE job_id IS NOT NULL AND id IN "
                                             f"({','.join('?' * len(body.ids))})", body.ids)] if body.ids else []
        for r in rows:
            c.execute("UPDATE resumes SET stage=?, stage_at=?, reject_reason=?, seen=1 WHERE id=?",
                      (body.stage, time.time(), body.reason.strip()[:60] if body.stage == "rejected" else None, r["id"]))
    for jid in {r["job_id"] for r in rows}:
        db.audit(jid, "stage", {"ids": [r["id"] for r in rows if r["job_id"] == jid], "stage": body.stage,
                                "reason": body.reason})
    return {"n": len(rows)}


# ------------------------------------------------------------------ 推荐给用人部门（免登录链接）
class ShareIn(BaseModel):
    ids: list[str]
    note: str = ""
    full: bool = False  # 附带原始简历（含联系方式）


SHARE_DAYS = 14


@app.post("/api/jobs/{job_id}/share")
def share(job_id: str, body: ShareIn):
    get_job(job_id)
    with db.conn() as c:
        ids = [r[0] for r in c.execute(f"SELECT id FROM resumes WHERE job_id=? AND status='done' AND id IN "
                                       f"({','.join('?' * len(body.ids))})", [job_id, *body.ids])] if body.ids else []
        if not ids:
            raise HTTPException(400, "请选择已完成初筛的简历")
        token = secrets.token_urlsafe(12)
        c.execute("INSERT INTO shares(token,job_id,resume_ids,note,created,full) VALUES (?,?,?,?,?,?)",
                  (token, job_id, db.j(ids), body.note.strip()[:300], time.time(), int(body.full)))
        c.executemany("UPDATE resumes SET stage='hm', stage_at=?, hm_verdict=NULL, hm_note=NULL, hm_at=NULL, seen=1 "
                      "WHERE id=?", [(time.time(), i) for i in ids])
    db.audit(job_id, "share", {"n": len(ids), "token": token[:4]})
    return {"token": token, "n": len(ids), "days": SHARE_DAYS}


def _share(token: str) -> dict:
    with db.conn() as c:
        s = db.row(c.execute("SELECT * FROM shares WHERE token=?", (token,)).fetchone())
    if not s or time.time() - s["created"] > SHARE_DAYS * 86400:
        raise HTTPException(404, "链接不存在或已过期，请联系 HR 重新发送")
    s["resume_ids"] = json.loads(s["resume_ids"]) if isinstance(s["resume_ids"], str) else s["resume_ids"]
    return s


@app.get("/api/share/{token}")
def share_view(token: str):
    """用人部门看到的内容：姓名、经历、岗位条件、AI 逐条依据。HR 勾了「附带原始简历」才给原件，否则只有隐去联系方式的文字。"""
    s = _share(token)
    job = get_job(s["job_id"])
    with db.conn() as c:
        rs = [db.row(r) for r in c.execute(f"SELECT id,seq,text,result,assessment,hm_verdict,hm_note,info FROM resumes "
                                           f"WHERE job_id=? AND id IN ({','.join('?' * len(s['resume_ids']))})",
                                           [s["job_id"], *s["resume_ids"]])]
    order = {rid: i for i, rid in enumerate(s["resume_ids"])}
    rs.sort(key=lambda r: order[r["id"]])
    for r in rs:
        r["info"] = {k: v for k, v in (r["info"] or {}).items() if k in ("name", "years", "company", "title", "work_time", "school", "major", "degree", "city")}
        r["pages"] = files.pages(r["id"]) if s["full"] else []
        r["marks"] = files.marks(r["id"], _quotes(r)) if r["pages"] else []
        if r["pages"]:
            r.pop("text", None)  # 有原件时不必再给文字版；没原件时仍给去掉联系方式的文字
    return {"full": bool(s["full"]), "job": {"title": job["title"], "criteria": [c for c in job["profile"]["criteria"] if not c.get("manual")],
                                                 "tasks": job["profile"].get("tasks") or []}, "note": s["note"],
            "company": db.settings()["company"], "created": s["created"], "days": SHARE_DAYS, "resumes": rs}


@app.get("/api/share/{token}/{rid}/page/{n}.png")
def share_page_png(token: str, rid: str, n: int):
    s = _share(token)
    p = files.page_png(rid, n - 1) if s["full"] and rid in s["resume_ids"] else None
    if not p:
        raise HTTPException(404, "没有这一页")
    return FileResponse(p, media_type="image/png")


class HmIn(BaseModel):
    resume_id: str
    verdict: str   # pass / hold / reject
    note: str = ""


@app.post("/api/share/{token}/feedback")
def share_feedback(token: str, body: HmIn):
    s = _share(token)
    if body.resume_id not in s["resume_ids"]:
        raise HTTPException(404, "这份简历不在本次推荐里")
    if body.verdict not in ("pass", "hold", "reject"):
        raise HTTPException(400, "反馈只能是：通过 / 待定 / 不合适")
    if body.verdict == "reject" and not body.note.strip():
        raise HTTPException(400, "选「不合适」时请简单写一下原因，方便 HR 调整筛选口径")
    with db.conn() as c:
        rr = db.row(c.execute("SELECT seq,info FROM resumes WHERE id=?", (body.resume_id,)).fetchone())
        if not rr:
            raise HTTPException(404, "这份简历已被 HR 删除")
        c.execute("UPDATE resumes SET hm_verdict=?, hm_note=?, hm_at=? WHERE id=?",
                  (body.verdict, body.note.strip()[:300], time.time(), body.resume_id))
    job = get_job(s["job_id"])
    label = {"pass": "通过", "hold": "待定", "reject": "不合适"}[body.verdict]
    db.notify("hm", f"用人部门反馈「{job['title']}」{(rr['info'] or {}).get('name') or '候选人 #' + str(rr['seq'])}：{label}" + (f"（{body.note.strip()[:30]}）" if body.note.strip() else ""),
              f"#/job/{s['job_id']}/cand?stage=hm&open={body.resume_id}")
    db.audit(s["job_id"], "hm_feedback", body.model_dump())
    return {"ok": True}


@app.get("/r/{token}")
def share_page(token: str):
    return FileResponse(os.path.join(STATIC, "share.html"))


# ------------------------------------------------------------------ 通知 / 设置 / 搜索 / 待办
@app.get("/api/notices")
def notices():
    with db.conn() as c:
        items = [db.row(r) for r in c.execute("SELECT * FROM notices ORDER BY id DESC LIMIT 30")]
        unread = c.execute("SELECT COUNT(*) FROM notices WHERE read=0").fetchone()[0]
    return {"unread": unread, "items": items}


@app.post("/api/notices/read")
def notices_read():
    with db.conn() as c:
        c.execute("UPDATE notices SET read=1")
    return {"ok": True}


class SettingsIn(BaseModel):
    company: str | None = None
    user_name: str | None = None
    auto_fetch: bool | None = None
    interval_min: int | None = None
    daily_cap: int | None = None


@app.get("/api/settings")
def get_settings():
    s = db.settings()
    return {"company": s["company"], "user_name": s["user_name"], "auto_fetch": s["auto_fetch"] == "1",
            "interval_min": int(s["interval_min"]), "daily_cap": int(s["daily_cap"]),
            "stages": STAGES, "reject_reasons": REJECT_REASONS}


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    d = {k: v for k, v in body.model_dump().items() if v is not None}
    if "auto_fetch" in d:
        d["auto_fetch"] = "1" if d["auto_fetch"] else "0"
    if "interval_min" in d:
        d["interval_min"] = min(max(int(d["interval_min"]), 5), 240)
    if "daily_cap" in d:
        d["daily_cap"] = min(max(int(d["daily_cap"]), 0), 5000)
    for k in ("company", "user_name"):
        if k in d:
            d[k] = d[k].strip()[:40]
    db.set_settings(d)
    db.audit(None, "settings", d)
    return get_settings()


class JobMetaIn(BaseModel):
    mail_keywords: str = ""


@app.put("/api/jobs/{job_id}/meta")
def job_meta(job_id: str, body: JobMetaIn):
    get_job(job_id)
    with db.conn() as c:
        c.execute("UPDATE jobs SET mail_keywords=? WHERE id=?", (body.mail_keywords.strip()[:200], job_id))
    return get_job(job_id)


@app.get("/api/search")
def search(q: str):
    q = q.strip()
    if not q:
        return {"jobs": [], "resumes": []}
    like = f"%{q}%"
    with db.conn() as c:
        jobs = [dict(r) for r in c.execute("SELECT id,title FROM jobs WHERE title LIKE ? LIMIT 5", (like,))]
        rs = [db.row(r) for r in c.execute(
            "SELECT r.id,r.job_id,r.seq,r.filename,r.stage,r.assessment,r.info,j.title job_title FROM resumes r "
            "LEFT JOIN jobs j ON j.id=r.job_id WHERE r.filename LIKE ? OR r.text LIKE ? OR r.mail_subject LIKE ? OR r.info LIKE ? "
            "ORDER BY r.created DESC LIMIT 12", (like, like, like, like))]
    return {"jobs": jobs, "resumes": rs}


@app.get("/api/todo")
def todo():
    """导航角标与提醒用的数字。"""
    with db.conn() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        live = "job_id IN (SELECT id FROM jobs)"
        t = {
            "inbox": q("SELECT COUNT(*) FROM resumes WHERE job_id IS NULL AND status='inbox'"),
            "unseen": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND status='done' AND seen=0 AND stage='screen'"),
            "screen": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND status='done' AND stage='screen'"),
            "running": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND status IN ('pending','screening')"),
            "failed": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND status='failed' AND stage<>'rejected'"),
            "hm_wait": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND stage='hm' AND hm_verdict IS NULL"),
            "hm_back": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND stage='hm' AND hm_verdict IS NOT NULL"),
            "interview": q(f"SELECT COUNT(*) FROM resumes WHERE {live} AND stage='interview'"),
            "today": q("SELECT COUNT(*) FROM resumes WHERE created>?", time.time() - 86400),
        }
    s, bs = db.settings(), _mailboxes()
    return {"todo": t, "mail": {"n": len(bs), "errors": sum(bool(b["last_error"]) for b in bs), "auto": s["auto_fetch"] == "1",
                                "last_check": max((b["last_check"] or 0 for b in bs), default=0) or None},
            "user_name": s["user_name"], "company": s["company"]}


@app.get("/api/library")
def library(stage: str = "", q: str = "", job: str = "", channel: str = "", tier: str = "", f: str = "", sort: str = "time", limit: int = 300,
            x: str = ""):
    """简历库 / 人才库：跨职位的全部简历。stage 可用逗号分隔多个。"""
    where, args = ["r.job_id IS NOT NULL"], []
    if stage:
        st = [x for x in stage.split(",") if x in STAGES]
        where.append(f"r.stage IN ({','.join('?' * len(st))})")
        args += st
    if job:
        where.append("r.job_id=?"); args.append(job)
    if channel == "upload":
        where.append("r.source<>'mail'")
    elif channel == "mail":
        where.append("r.source='mail' AND COALESCE(r.channel,'')=''")
    elif channel:
        where.append("r.channel=?"); args.append(channel)
    if q.strip():
        where.append("(r.info LIKE ? OR r.filename LIKE ? OR r.text LIKE ? OR j.title LIKE ?)")
        args += [f"%{q.strip()}%"] * 4
    with db.conn() as c:
        rs = [db.row(r) for r in c.execute(
            "SELECT r.id,r.job_id,r.seq,r.filename,r.status,r.error,r.stage,r.stage_at,r.reject_reason,r.seen,r.source,r.channel,r.created,"
            "r.info,r.note,r.hm_verdict,r.hm_note,r.review,r.assessment,r.profile_version,r.mail_subject,json_extract(r.result,'$.summary') summary,"
            "j.version job_version,j.title job_title FROM resumes r JOIN jobs j ON j.id=r.job_id WHERE "
            + " AND ".join(where) + " ORDER BY COALESCE(r.stage_at,r.created) DESC", args)]
        cnt = dict(c.execute("SELECT stage, COUNT(*) FROM resumes WHERE job_id IN (SELECT id FROM jobs) "
                             + ("AND job_id=? " if job else "") + "GROUP BY stage", (job,) if job else ()).fetchall())
        jobs = [dict(x) for x in c.execute("SELECT id,title FROM jobs ORDER BY created DESC")]
    ok = lambda r: r["status"] == "done" and isinstance(r["assessment"], dict)
    tiers = {k: sum(ok(r) and r["assessment"]["tier"] == k for r in rs) for k in "ABC"}
    facets = {"all": len(rs), **tiers, "unseen": sum(ok(r) and not r["seen"] for r in rs), "todo": sum(not ok(r) for r in rs),
              "back": sum(bool(r["hm_verdict"]) for r in rs), "wait": sum(r["stage"] == "hm" and not r["hm_verdict"] for r in rs)}
    if tier in ("A", "B", "C"):
        rs = [r for r in rs if ok(r) and r["assessment"]["tier"] == tier]
    keep = {"unseen": lambda r: ok(r) and not r["seen"], "todo": lambda r: not ok(r), "back": lambda r: bool(r["hm_verdict"]),
            "wait": lambda r: r["stage"] == "hm" and not r["hm_verdict"]}.get(f)
    if keep:
        rs = [r for r in rs if keep(r)]
    try:
        xf = json.loads(x) if x else {}
    except ValueError:
        xf = {}
    if isinstance(xf, dict) and xf:
        rs = [r for r in rs if _xmatch(r, xf)]
    for r in rs:
        r["stale"] = bool(r["profile_version"]) and r["profile_version"] != r["job_version"]
    if sort == "score":
        rs = sorted((r for r in rs if ok(r)), key=lambda r: (r["assessment"]["tier"], -(r["assessment"].get("total") or 0))) + [r for r in rs if not ok(r)]
    return {"total": len(rs), "items": rs[:max(1, min(limit, 1000))], "stages": {k: cnt.get(k, 0) for k in STAGES}, "jobs": jobs,
            "facets": facets, "channels": mailbox.CHANNEL_NAME}


@app.get("/api/library/export.xlsx")
def library_export(stage: str = "", q: str = "", job: str = "", channel: str = "", tier: str = "", f: str = "", sort: str = "time",
                   x: str = "", ids: str = ""):
    """简历库 / 人才库一键导出：按界面上当前的筛选（或勾选的 ids）导出，每人一行，
    带注意要点、需要问清的特殊经历、面试追问清单。只用已有数据拼，不调用模型、不扣点。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    pick = [i for i in ids.split(",") if i]
    items = library(stage=stage, q=q, job=job, channel=channel, tier=tier, f=f, sort=sort, limit=1000, x=x)["items"]
    if pick:
        items = [r for r in items if r["id"] in pick] or items
    order = [r["id"] for r in items]
    with db.conn() as c:
        full = {r["id"]: r for r in (db.row(y) for y in c.execute(
            f"SELECT * FROM resumes WHERE id IN ({','.join('?' * len(order))})", order))} if order else {}
        jobs = {j["id"]: j for j in (db.row(y) for y in c.execute("SELECT * FROM jobs"))}
    wb = Workbook()
    ws = wb.active
    ws.title = "人才库" if set(stage.split(",")) <= {"interview", "rejected"} and stage else "简历库"
    head = ["职位", "姓名", "档位", "分数", "阶段", "电话", "邮箱", "学历", "学校", "最近公司", "最近职位", "期望薪资", "求职意向",
            "渠道", "一句话概括", "为什么在这一档", "注意要点（给 HR 看）", "特殊经历需要问的", "面试追问清单", "未入选原因", "用人部门反馈", "备注"]
    ws.append(head)
    for rid in order:
        r, j = full.get(rid), jobs.get((full.get(rid) or {}).get("job_id"))
        if not r or not j:
            continue
        i = r["info"] if isinstance(r["info"], dict) else {}
        a = r["assessment"] if r["status"] == "done" and isinstance(r["assessment"], dict) else None
        sal = i.get("salary") if isinstance(i.get("salary"), list) else None
        ch = mailbox.CHANNEL_NAME.get(r["channel"] or "", "邮箱" if r["source"] == "mail" else "手动上传")
        if a and isinstance(r["result"], dict):
            tips, spc, itv = outreach.tips(j, r), outreach.rows_text(outreach.special(j, r)), outreach.rows_text(outreach.interview(j, r))
            spc = spc or "无"
        else:
            tips, spc, itv = [f"还没有初筛结果（{r['status']}）"], "", ""
        ws.append([j["title"], i.get("name") or f"候选人 #{r['seq']}", (a or {}).get("tier", ""),
                   round(a["total"] * 100) if a and a.get("total") is not None else "", STAGES.get(r["stage"], ""),
                   i.get("phone", ""), i.get("email", ""), i.get("degree", ""), i.get("school", ""), i.get("company", ""), i.get("title", ""),
                   f"{sal[0]:g}–{sal[-1]:g}k" if sal else "", i.get("intent", ""), ch,
                   (r["result"] or {}).get("summary", "") if isinstance(r["result"], dict) else "",
                   tier_note(a), "\n".join(f"· {t}" for t in tips), spc, itv,
                   r.get("reject_reason") or "", "；".join(z for z in (r.get("hm_verdict"), r.get("hm_note")) if z), r.get("note") or ""])
    widths = (14, 10, 6, 6, 10, 14, 22, 8, 16, 18, 14, 10, 16, 10, 36, 30, 48, 48, 70, 16, 24, 20)
    for k, w in enumerate(widths):
        ws.column_dimensions[ws.cell(1, k + 1).column_letter].width = w
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "C2"
    note = wb.create_sheet("说明")
    for line in ["本表是 AI 初筛参考，不构成录用或淘汰决定。档位、注意要点、追问都根据简历原文和岗位要求按规则生成。",
                 "「注意要点」「特殊经历需要问的」只用于电话和面试时问清楚，薪资、资历、城市这类提示不影响分档。",
                 "性别、年龄、婚育、籍贯等不参与判断，也不要在面试中询问。姓名和联系方式只供联系候选人，请勿外传。",
                 f"导出时间：{time.strftime('%Y-%m-%d %H:%M')}，共 {ws.max_row - 1} 位"]:
        note.append([line])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = quote(f"{ws.title}_{time.strftime('%Y%m%d')}.xlsx")
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


_DEG_RANK = {"中专": 0, "高中": 0, "大专": 1, "本科": 2, "硕士": 3, "博士": 4}


def _xmatch(r: dict, xf: dict) -> bool:
    """列表上方的筛选（像 Excel 表头筛选）：只按已有数据过滤，不调用模型。简历没写的那项筛掉。"""
    a = r["assessment"] if r["status"] == "done" and isinstance(r["assessment"], dict) else None
    i = r["info"] if isinstance(r["info"], dict) else {}
    def rng(v, key):
        lo, hi = (xf.get(key) or [None, None])[:2]
        if lo in (None, "") and hi in (None, ""):
            return True
        if v is None:
            return False
        return (lo in (None, "") or v >= float(lo)) and (hi in (None, "") or v <= float(hi))
    if xf.get("score") and not (a and a.get("total") is not None and rng(round(a["total"] * 100), "score")):
        return False
    g = xf.get("gate")
    if g:
        if not a:
            return False
        fail = bool(a.get("must_fail") or a.get("filter_fail"))
        wait = bool(a.get("must_unknown") or a.get("must_verify") or a.get("filter_unknown"))
        if {"ok": fail or wait, "wait": fail or not wait, "fail": not fail}.get(g, False):
            return False
    if xf.get("degree") in _DEG_RANK and _DEG_RANK.get(i.get("degree"), -1) < _DEG_RANK[xf["degree"]]:
        return False
    if xf.get("years") and not rng(i.get("years") if i.get("years") is not None else i.get("work_years"), "years"):
        return False
    if xf.get("age") and not rng(i.get("age"), "age"):
        return False
    if xf.get("gender") in ("男", "女") and i.get("gender") != xf["gender"]:
        return False
    cs = [c for c in (xf.get("cities") or []) if c]
    if cs and not any(c in (i.get("exp_city") or "") or c in (i.get("city") or "") for c in cs):
        return False
    days = xf.get("days")
    if days and r["created"] < time.time() - float(days) * 86400:
        return False
    return True


@app.get("/api/report")
def report():
    """报表中心：各职位漏斗、渠道效果、未入选原因。只数已有数据，不调用模型。"""
    with db.conn() as c:
        jobs = [db.row(r) for r in c.execute("SELECT id,title,status,created FROM jobs ORDER BY created DESC")]
        rs = [db.row(r) for r in c.execute("SELECT job_id,status,stage,source,channel,reject_reason,assessment,review,created FROM resumes "
                                           "WHERE job_id IN (SELECT id FROM jobs)")]
        raters = {}
        for jid, rt in c.execute("SELECT DISTINCT job_id, rater FROM hr_labels"):
            raters.setdefault(jid, []).append(rt)
    t = lambda r: r["assessment"]["tier"] if r["status"] == "done" and isinstance(r["assessment"], dict) else None

    def funnel(xs):
        return {"n": len(xs), "done": sum(t(x) is not None for x in xs), "failed": sum(x["status"] == "failed" for x in xs),
                **{k: sum(t(x) == k for x in xs) for k in "ABC"},
                "hm": sum(x["stage"] == "hm" for x in xs), "interview": sum(x["stage"] == "interview" for x in xs),
                "rejected": sum(x["stage"] == "rejected" for x in xs)}
    ch: dict = {}
    for r in rs:
        k = r["channel"] or ("mail" if r["source"] == "mail" else "upload")
        ch.setdefault(k, []).append(r)
    why: dict = {}
    for r in rs:
        if r["stage"] == "rejected":
            k = (r["reject_reason"] or "其他").split("：")[0]
            why[k] = why.get(k, 0) + 1
    names = mailbox.CHANNEL_NAME | {"upload": "手动上传", "mail": "邮箱（未识别渠道）"}
    today = time.localtime()
    day0 = time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))
    days = [{"d": time.strftime("%m-%d", time.localtime(day0 - 86400 * i)),
             "n": sum(day0 - 86400 * i <= r["created"] < day0 - 86400 * (i - 1) for r in rs)} for i in range(13, -1, -1)]
    return {"total": funnel(rs), "review": {k: sum(r["review"] == k for r in rs) for k in ("ok", "wrong")}, "days": days,
            "jobs": [{**j, **funnel([r for r in rs if r["job_id"] == j["id"]]), "raters": raters.get(j["id"], [])} for j in jobs],
            "channels": sorted(({"k": k, "name": names.get(k, k), **funnel(v)} for k, v in ch.items()), key=lambda x: -x["n"]),
            "reasons": sorted(({"reason": k, "n": v} for k, v in why.items()), key=lambda x: -x["n"])}


def _requeue(job_id: str) -> int:
    """岗位要求内容改了（条件、典型工作、同岗定义、行业）：按旧要求判断过的简历自动排队重新判断。
    必须在事件循环里调用（async 接口）。HR 确认过的「必须满足」由 _carry_confirm 保留。"""
    ver = get_job(job_id)["version"]
    with db.conn() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM resumes WHERE job_id=? AND text<>'' AND status IN ('done','failed') "
                                       "AND COALESCE(profile_version,-1)<>?", (job_id, ver)).fetchall()]
        c.executemany("UPDATE resumes SET status='pending' WHERE id=?", [(i,) for i in ids])
    for i in ids:
        _spawn(_screen_one(job_id, i))
    if ids:
        db.audit(job_id, "auto_rescreen", {"n": len(ids), "version": ver})
    return len(ids)


@app.post("/api/jobs/{job_id}/rescreen")
async def rescreen(job_id: str, only_failed: bool = False, only_stale: bool = False):
    job = get_job(job_id)
    with db.conn() as c:
        q = "SELECT id FROM resumes WHERE job_id=? AND text<>''" + (" AND status='failed'" if only_failed else "") \
            + (" AND status='done' AND profile_version IS NOT NULL AND profile_version<>?" if only_stale else "")
        ids = [r[0] for r in c.execute(q, (job_id, job["version"]) if only_stale else (job_id,)).fetchall()]
        c.executemany("UPDATE resumes SET status='pending' WHERE id=?", [(i,) for i in ids])
    for i in ids:
        _spawn(_screen_one(job_id, i))
    return {"n": len(ids)}


def _ranked(job_id: str) -> tuple[dict, list]:
    job = get_job(job_id)
    with db.conn() as c:
        rs = [db.row(r) for r in c.execute("SELECT * FROM resumes WHERE job_id=? ORDER BY seq", (job_id,)).fetchall()]
    done = [r for r in rs if r["status"] == "done" and r["assessment"]]
    ordered = rank(done)
    rest = [r for r in rs if r not in done]
    for i, r in enumerate(ordered, 1):
        r["rank"] = i
    return job, ordered + rest


@app.get("/api/jobs/{job_id}/results")
def results(job_id: str):
    job, rs = _ranked(job_id)
    for r in rs:
        r.pop("text", None)
        r["stale"] = bool(r.get("profile_version")) and r["profile_version"] != job["version"]
    with db.conn() as c:
        pts = c.execute("SELECT COALESCE(SUM(points),0) FROM ledger WHERE job_id=?", (job_id,)).fetchone()[0]
    counts = {s: sum(r["status"] == s for r in rs) for s in ("pending", "screening", "done", "failed")}
    stages = {k: sum((r.get("stage") or "screen") == k for r in rs) for k in STAGES}
    return {"job": job, "resumes": rs, "counts": counts, "stages": stages, "points": pts}


@app.get("/api/resumes/{rid}")
def resume_detail(rid: str):
    with db.conn() as c:
        r = db.row(c.execute("SELECT * FROM resumes WHERE id=?", (rid,)).fetchone())
        if r and not r["seen"] and r["status"] == "done":  # HR 打开过 = 已读
            c.execute("UPDATE resumes SET seen=1 WHERE id=?", (rid,))
    if not r:
        raise HTTPException(404, "简历不存在")
    r["tier_note"] = tier_note(r["assessment"] if isinstance(r["assessment"], dict) else None)
    return r


def _quotes(r: dict) -> list[tuple[str, str]]:
    res = r["result"] if isinstance(r["result"], dict) else {}
    out = []
    for cid, x in [(x["id"], x) for x in res.get("results", [])] + [("fit", res.get("fit") or {}), ("ach", res.get("achievement") or {})] + [(x["id"], x) for x in res.get("tasks") or []]:
        out += [(cid, r["text"][q["start"]:q["end"]]) for q in x.get("quotes") or [] if q.get("found")]
    return out


@app.get("/api/resumes/{rid}/view")
def resume_view(rid: str):
    """原简历的页数和引用位置。没有原件（旧数据）或转不了时 pages 为空，界面退回文字版。"""
    r = resume_detail(rid)
    pgs = files.pages(rid)
    return {"has_file": bool(files.orig(rid)), "pages": pgs, "marks": files.marks(rid, _quotes(r)) if pgs else []}


@app.get("/api/resumes/{rid}/page/{n}.png")
def resume_page(rid: str, n: int):
    resume_detail(rid)
    p = files.page_png(rid, n - 1)
    if not p:
        raise HTTPException(404, "没有这一页")
    return FileResponse(p, media_type="image/png")


@app.get("/api/resumes/{rid}/view.pdf")
def resume_pdf(rid: str):
    """在新窗口看 / 打印。"""
    resume_detail(rid)
    p = files.view_pdf(rid)
    if not p:
        raise HTTPException(404, "这份简历没有可预览的文件")
    return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": "inline; filename=resume.pdf"})


@app.get("/api/resumes/{rid}/file")
def resume_file(rid: str):
    """下载原件。一律按附件下载，不在本站打开（HTML 简历可能带脚本）。"""
    r = resume_detail(rid)
    p = files.orig(rid)
    if not p:
        raise HTTPException(404, "没有保存这份简历的原件")
    return FileResponse(p, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(os.path.basename(r['filename'] or 'resume'))}", "X-Content-Type-Options": "nosniff"})


class InfoIn(BaseModel):
    name: str | None = None
    gender: str | None = None
    age: int | None = None
    phone: str | None = None
    email: str | None = None
    note: str | None = None


@app.put("/api/resumes/{rid}/info")
def resume_info(rid: str, body: InfoIn):
    """HR 改识别错的信息、写备注。只用于展示，不进 AI 判断。"""
    r = resume_detail(rid)
    d = {k: v for k, v in body.model_dump().items() if v is not None}
    note = d.pop("note", None)
    info = r["info"] if isinstance(r["info"], dict) else {}
    info = {k: v for k, v in {**info, **{k: v.strip()[:60] if isinstance(v, str) else v for k, v in d.items()}}.items() if v}
    with db.conn() as c:
        c.execute("UPDATE resumes SET info=?, note=COALESCE(?,note) WHERE id=?", (db.j(info), note.strip()[:500] if note is not None else None, rid))
    return resume_detail(rid)


@app.post("/api/resumes/{rid}/confirm")
def confirm_must(rid: str, body: ConfirmIn):
    """HR 问过候选人后，把「简历没写明」的必须项定下来，马上重新分档。不调用模型、不扣点。"""
    r = resume_detail(rid)
    if not r["job_id"] or r["status"] != "done" or not isinstance(r["result"], dict):
        raise HTTPException(400, "这份简历还没有初筛结果")
    job = get_job(r["job_id"])
    if r["profile_version"] != job["version"]:
        raise HTTPException(409, "岗位要求改过，请先重新判断这份简历")
    c0 = next((c for c in job["profile"]["criteria"] if c["id"] == body.criterion_id and c["type"] == "must" and not c.get("manual")), None)
    out = r["result"]
    x = next((x for x in out.get("results") or [] if x["id"] == body.criterion_id), None)
    if not c0 or not x:
        raise HTTPException(404, "没有这条必须满足的要求")
    prev = (x.get("confirmed") or {}).get("ai") or x["verdict"]
    if body.ok is None:
        x["verdict"] = prev
        x.pop("confirmed", None)
    else:
        x["verdict"] = "符合" if body.ok else "不符合"
        x["confirmed"] = {"ok": body.ok, "ai": prev, "text": c0["text"], "at": time.time()}
    a = assess(job["profile"]["criteria"], out, job["profile"], r.get("info"))
    with db.conn() as c:
        c.execute("UPDATE resumes SET result=?, assessment=? WHERE id=?", (db.j(out), db.j(a), rid))
    db.audit(job["id"], "confirm_must", {"resume_id": rid, **body.model_dump()})
    return resume_detail(rid)


class FeedbackIn(BaseModel):
    criterion_id: str  # 条件 id，或 fit（经验对口）/ ach（成果）
    verdict: str
    reason: str = ""
    kind: str = "fact"  # fact 事实看错 / scale 尺度不对 / pref 我的偏好不同（只记录，不进判断样例）


KINDS = {"fact": "事实看错了", "scale": "判断尺度不对", "pref": "我的偏好不同"}


@app.post("/api/resumes/{rid}/feedback")
def feedback(rid: str, body: FeedbackIn):
    """HR 纠正某一条判断 → 写入该岗位的校准样例，之后重跑时作为参照。"""
    allowed = {"fit": list(FIT), "ach": list(ACH)}.get(body.criterion_id) or (list(TASK) if re.fullmatch(r"t\d+", body.criterion_id) else VERDICTS)
    if body.verdict not in allowed:
        raise HTTPException(400, "判断只能是：" + " / ".join(allowed))
    if body.kind not in KINDS:
        raise HTTPException(400, "纠正类型只能是：" + " / ".join(KINDS.values()))
    r = resume_detail(rid)
    job = get_job(r["job_id"])
    out = r["result"] or {}
    if body.criterion_id in ("fit", "ach"):
        d = out.get({"fit": "fit", "ach": "achievement"}[body.criterion_id]) or {}
        res = {"verdict": d.get("level"), "quotes": d.get("quotes") or []}
    elif re.fullmatch(r"t\d+", body.criterion_id):
        d = next((x for x in out.get("tasks") or [] if x["id"] == body.criterion_id), None) or {}
        res = {"verdict": d.get("level"), "quotes": d.get("quotes") or []}
    else:
        res = next((x for x in out.get("results", []) if x["id"] == body.criterion_id), None)
    evidence = (res and res["quotes"] and res["quotes"][0]["text"]) or ""
    cal = [x for x in job["calibration"] if not (x["resume_id"] == rid and x["criterion_id"] == body.criterion_id)]
    cal.append({"resume_id": rid, "criterion_id": body.criterion_id, "verdict": body.verdict,
                "was": res["verdict"] if res else None, "evidence": evidence, "reason": body.reason.strip()[:80],
                "kind": body.kind})
    with db.conn() as c:
        c.execute("UPDATE jobs SET calibration=? WHERE id=?", (db.j(cal), job["id"]))
        c.execute("UPDATE resumes SET review='wrong' WHERE id=?", (rid,))
    db.audit(job["id"], "feedback", cal[-1])
    return {"calibration": cal}


class ReviewIn(BaseModel):
    review: str  # ok / wrong / ""（撤销）


@app.post("/api/resumes/{rid}/review")
def review(rid: str, body: ReviewIn):
    """HR 对整份初筛结果的复核：判得对 / 判错了。只记录，不改结果；判错了的具体纠正走 feedback。"""
    if body.review not in ("ok", "wrong", ""):
        raise HTTPException(400, "review 只能是 ok / wrong")
    r = resume_detail(rid)
    with db.conn() as c:
        c.execute("UPDATE resumes SET review=? WHERE id=?", (body.review or None, rid))
    db.audit(r["job_id"], "review", {"resume_id": rid, "review": body.review})
    return {"ok": True}


@app.delete("/api/jobs/{job_id}/calibration")
def delete_calibration(job_id: str, resume_id: str, criterion_id: str):
    """AI 学习中心里撤回一条校准样例。"""
    job = get_job(job_id)
    cal = [x for x in job["calibration"] if not (x["resume_id"] == resume_id and x["criterion_id"] == criterion_id)]
    with db.conn() as c:
        c.execute("UPDATE jobs SET calibration=? WHERE id=?", (db.j(cal), job_id))
    db.audit(job_id, "delete_calibration", {"resume_id": resume_id, "criterion_id": criterion_id})
    return {"calibration": cal}


# ------------------------------------------------------------------ 总览 / AI 学习中心
@app.get("/api/overview")
def overview():
    with db.conn() as c:
        jobs = [db.row(r) for r in c.execute("SELECT id,title,created,version,calibration FROM jobs ORDER BY created DESC")]
        rs = [db.row(r) for r in c.execute("SELECT id,job_id,status,assessment,result,review FROM resumes")]
        raters = {}
        for jid, rt in c.execute("SELECT DISTINCT job_id, rater FROM hr_labels"):
            raters.setdefault(jid, []).append(rt)
    out, tot = [], {"jobs": len(jobs), "resumes": 0, "running": 0, "failed": 0, "A": 0, "B": 0, "C": 0,
                    "quotes": 0, "found": 0, "ok": 0, "wrong": 0, "lessons": 0, "injection": 0}
    for j in jobs:
        mine = [r for r in rs if r["job_id"] == j["id"]]
        t = {"A": 0, "B": 0, "C": 0}
        for r in mine:
            a = r["assessment"] if isinstance(r["assessment"], dict) else None
            if r["status"] == "done" and a:
                t[a["tier"]] += 1
            res = r["result"] if isinstance(r["result"], dict) else {}
            for x in res.get("results", []):
                for q in x.get("quotes", []):
                    tot["quotes"] += 1
                    tot["found"] += bool(q.get("found"))
            tot["injection"] += bool(res.get("injection"))
            if r["review"] in ("ok", "wrong"):
                tot[r["review"]] += 1
        running = sum(r["status"] in ("pending", "screening") for r in mine)
        failed = sum(r["status"] == "failed" for r in mine)
        tot["resumes"] += len(mine); tot["running"] += running; tot["failed"] += failed
        tot["lessons"] += len(j["calibration"] or [])
        for k in t:
            tot[k] += t[k]
        out.append({"id": j["id"], "title": j["title"], "created": j["created"], "version": j["version"],
                    "n": len(mine), "running": running, "failed": failed, "tiers": t,
                    "lessons": len(j["calibration"] or []), "raters": raters.get(j["id"], [])})
    return {"total": tot, "jobs": out}


@app.get("/api/learning")
def learning():
    """AI 学习中心：HR 的每一次纠正（校准样例）+ 复核统计。"""
    with db.conn() as c:
        jobs = [db.row(r) for r in c.execute("SELECT id,title,created,profile,calibration FROM jobs ORDER BY created DESC")]
        names = {r["id"]: {"seq": r["seq"], "filename": r["filename"], "info": r["info"] or {}} for r in map(db.row, c.execute("SELECT id, seq, filename, info FROM resumes"))}
        rev = c.execute("SELECT job_id, review, COUNT(*) FROM resumes WHERE review IS NOT NULL GROUP BY job_id, review").fetchall()
    stats = {}
    for jid, rv, n in rev:
        stats.setdefault(jid, {"ok": 0, "wrong": 0})[rv] = n
    items = []
    for j in jobs:
        crit = {c["id"]: c["text"] for c in j["profile"]["criteria"]} | {"fit": "经验对口", "ach": "成果"} | \
            {t["id"]: "经验对口：" + t["text"] for t in j["profile"].get("tasks") or []}
        for x in j["calibration"] or []:
            items.append({**x, "job_id": j["id"], "job_title": j["title"], "criterion": crit.get(x["criterion_id"], "（条件已删除）"),
                          **names.get(x["resume_id"], {"gone": True})})
    return {"items": items, "jobs": [{"id": j["id"], "title": j["title"], "created": j["created"], "lessons": len(_cal(j["calibration"])),
                                      "records": len(j["calibration"] or []),
                                      **stats.get(j["id"], {"ok": 0, "wrong": 0})} for j in jobs]}


# ------------------------------------------------------------------ HR 盲排与一致率
class LabelsIn(BaseModel):
    rater: str
    tiers: dict[str, str]          # resume_id -> A/B/C
    top5: list[str] = []


@app.post("/api/jobs/{job_id}/hr_labels")
def hr_labels(job_id: str, body: LabelsIn):
    get_job(job_id)
    rater = body.rater.strip() or "HR"
    with db.conn() as c:
        c.execute("DELETE FROM hr_labels WHERE job_id=? AND rater=?", (job_id, rater))
        c.executemany("INSERT INTO hr_labels VALUES (?,?,?,?,?)",
                      [(job_id, rater, rid, t, int(rid in body.top5)) for rid, t in body.tiers.items() if t in TIER_VAL])
    db.audit(job_id, "hr_labels", {"rater": rater, "n": len(body.tiers)})
    return agreement(job_id)


@app.get("/api/jobs/{job_id}/agreement")
def agreement(job_id: str):
    job, rs = _ranked(job_id)
    done = [r for r in rs if r.get("rank")]
    sys_key = {r["id"]: system_key(r["assessment"]) for r in done}
    sys_tier = {r["id"]: r["assessment"]["tier"] for r in done}
    sys_order = [r["id"] for r in done]
    with db.conn() as c:
        lab = [dict(x) for x in c.execute("SELECT * FROM hr_labels WHERE job_id=?", (job_id,)).fetchall()]
    raters = sorted({x["rater"] for x in lab})
    by = {rt: {x["resume_id"]: x for x in lab if x["rater"] == rt} for rt in raters}
    names = {r["id"]: (r["info"] or {}).get("name") or r["filename"] for r in rs}
    out = {"n": len(done), "raters": []}
    for rt in raters:
        tiers = {k: v["tier"] for k, v in by[rt].items() if k in sys_key}
        hr_val = {k: TIER_VAL[v] for k, v in tiers.items()}
        hr_top = [k for k, v in by[rt].items() if v["top5"]]
        sys_top = sys_order[:len(hr_top) or 5]
        dis = disagreements(sys_order, tiers)
        for d in dis:
            r = next(x for x in done if x["id"] == d["id"])
            a = r["assessment"]
            d.update({"filename": names[d["id"]], "sys_tier": a["tier"], "sys_summary": (r["result"] or {}).get("summary", ""),
                      "must_fail": a["must_fail"], "must_unknown": a["must_unknown"],
                      "must_verify": a.get("must_verify", [])})
        out["raters"].append({"rater": rt, "n": len(tiers), "pairwise": pairwise(sys_key, hr_val),
                              "tier_exact": tier_agreement(sys_tier, tiers),
                              "top": topk_overlap(sys_top, hr_top, len(done)) if hr_top else None,
                              "disagreements": dis})
    if len(raters) >= 2:
        a, b = raters[:2]
        va = {k: TIER_VAL[v["tier"]] for k, v in by[a].items()}
        vb = {k: TIER_VAL[v["tier"]] for k, v in by[b].items()}
        ta = [k for k, v in by[a].items() if v["top5"]]
        tb = [k for k, v in by[b].items() if v["top5"]]
        out["hr_vs_hr"] = {"raters": [a, b], "pairwise": pairwise(va, vb),
                           "tier_exact": tier_agreement({k: v["tier"] for k, v in by[a].items()},
                                                        {k: v["tier"] for k, v in by[b].items()}),
                           "top": topk_overlap(ta, tb, len(done)) if ta and tb else None}
    return out


# ------------------------------------------------------------------ 导出 / 状态
@app.get("/api/jobs/{job_id}/export.xlsx")
def export(job_id: str):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    job, rs = _ranked(job_id)
    crit = job["profile"]["criteria"]
    wb = Workbook()
    ws = wb.active
    ws.title = "初筛结果"
    base = lambda r: [(r["info"] or {}).get(k, "") for k in ("name", "phone", "email", "company", "school")] + \
        [mailbox.CHANNEL_NAME.get(r["channel"] or "", "邮箱" if r["source"] == "mail" else "手动上传"), STAGES.get(r["stage"], "")]
    head = ["名次", "档位", "姓名", "电话", "邮箱", "最近公司", "学校", "渠道", "阶段", "摘要", "必须满足的没达到", "必须满足的待确认"] + \
           [f"{c['text']}（{TYPES[c['type']]}）" for c in crit]
    ws.append(head)
    fill = {"符合": "E3F1E0", "部分符合": "FFF3D6", "不符合": "F9DEDC", "未提及": "EEEEEE"}
    for r in rs:
        if not r.get("rank"):
            ws.append(["—", "—"] + base(r) + [f"未完成：{r['status']} {r.get('error') or ''}"])
            continue
        a, res = r["assessment"], {x["id"]: x for x in r["result"]["results"]}
        cells = []
        for c in crit:
            x = res.get(c["id"]) if not c.get("manual") else None
            if not x:
                cells.append("需人工核对（AI 不判断、不计分）" if c.get("manual") else "")
                continue
            q = "；".join(f"「{qq['text']}」" for qq in x["quotes"])
            cells.append(f"{x['verdict']}\n{q}\n{x['reason']}".strip())
        ws.append([r["rank"], a["tier"]] + base(r) + [r["result"]["summary"], "；".join(a["must_fail"]),
                   "；".join(a["must_unknown"] + [f"{t}（简历未写，待核实）" for t in a.get("must_verify", [])])] + cells)
        for k, c in enumerate(crit):
            x = res.get(c["id"]) if not c.get("manual") else None
            if x:
                ws.cell(ws.max_row, 13 + k).fill = PatternFill("solid", fgColor=fill[x["verdict"]])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 14 if col[0].column <= 9 else 32
        for cell in col:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "D2"
    note = wb.create_sheet("说明")
    for line in ["本结果为 AI 初筛参考：按 JD 逐条比对并引用简历原文，不构成录用或淘汰决定。",
                 "档位：A 70 分以上且必须满足的都达到；B 40–70 分，或分数够但有必须满足的待确认；C 不到 40 分或必须满足的没达到。",
                 "AI 打分时看不到姓名、性别、年龄、联系方式；性别、年龄、婚育、籍贯等不参与判断。表中的姓名和联系方式只供 HR 联系候选人。",
                 f"导出时间：{time.strftime('%Y-%m-%d %H:%M')}"]:
        note.append([line])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fn = f"jianpin_{job_id}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename={fn}"})


def lan_ip() -> str:
    """本机局域网地址：发给用人部门的链接不能用 127.0.0.1。"""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))  # 不真正发包，只为取出口网卡地址
            return sk.getsockname()[0]
    except OSError:
        return ""


class OutreachIn(BaseModel):
    ids: list[str] = []
    tpl: str | None = None   # 不传 = 用这个职位存的模板


def _outreach_rows(job_id: str, ids: list[str], tpl: str | None):
    job = get_job(job_id)
    tpl = (tpl if tpl is not None else (job["meta"] or {}).get("outreach_tpl")) or outreach.DEFAULT
    s = db.settings()
    _, rs = _ranked(job_id)
    pick = [r for r in rs if r["id"] in ids] if ids else [r for r in rs if r.get("rank") and r["assessment"]["tier"] == "A" and r["stage"] == "screen"]
    ch = mailbox.CHANNEL_NAME | {"": ""}
    return job, tpl, [{"id": r["id"], "name": (r["info"] or {}).get("name") or f"候选人 #{r['seq']}", "tier": (r["assessment"] or {}).get("tier", ""),
                       "phone": (r["info"] or {}).get("phone") or "", "channel": ch.get(r["channel"] or "", "") or ("手动上传" if r["source"] == "upload" else "邮箱"),
                       "msg": outreach.render(tpl, job, r, s["company"], s["user_name"]), "tips": outreach.tips(job, r),
                       "interview": outreach.interview(job, r), "special": outreach.special(job, r)}
                      for r in pick if r["status"] == "done"]


@app.post("/api/jobs/{job_id}/outreach")
def outreach_list(job_id: str, body: OutreachIn):
    """生成沟通话术和提示。不调用模型、不扣点、不代发。"""
    job, tpl, rows = _outreach_rows(job_id, body.ids, body.tpl)
    return {"tpl": tpl, "default": outreach.DEFAULT, "fields": outreach.FIELDS, "items": rows}


class TplIn(BaseModel):
    tpl: str


@app.put("/api/jobs/{job_id}/outreach_tpl")
def outreach_tpl(job_id: str, body: TplIn):
    job = get_job(job_id)
    meta = dict(job["meta"] or {})
    t = body.tpl.strip()[:1500]
    if t and t != outreach.DEFAULT:
        meta["outreach_tpl"] = t
    else:
        meta.pop("outreach_tpl", None)
    with db.conn() as c:
        c.execute("UPDATE jobs SET meta=? WHERE id=?", (db.j(meta), job_id))
    return {"ok": True}


@app.get("/api/jobs/{job_id}/outreach.xlsx")
def outreach_export(job_id: str, ids: str = ""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    job, _, rows = _outreach_rows(job_id, [i for i in ids.split(",") if i], None)
    wb = Workbook()
    ws = wb.active
    ws.title = "沟通话术"
    ws.append(["姓名", "档位", "电话", "渠道", "发给候选人的话术（复制到招聘平台）", "沟通提示（给 HR 自己看）",
               "面试追问", "特殊经历要问的", "求职意向", "期望薪资", "到岗时间", "沟通记录"])
    for x in rows:
        ws.append([x["name"], x["tier"], x["phone"], x["channel"], x["msg"], "\n".join(f"· {t}" for t in x["tips"]),
                   outreach.rows_text(x["interview"]), outreach.rows_text(x["special"]) or "无", "", "", "", ""])
    for col, w in zip("ABCDEFGHIJKL", (12, 6, 15, 10, 60, 48, 70, 50, 12, 12, 12, 30)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in ws[1]:
        cell.font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = quote(f"{job['title']}_沟通话术.xlsx")
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


# 收费体系（给用户看的版本）：1 点 = 0.10 元，按实际用到的功能扣点，失败、重复不扣
PRICES = [("parse", "简历解析建档", "认出姓名、联系方式、工作经历，生成可搜索的档案", 2),
          ("screen", "AI 比对与排序", "逐条对照岗位要求给出依据和 A/B/C 档；改了岗位要求后重新判断也按这个价", 3),
          ("outreach", "沟通话术与提示", "按候选人情况生成开场话术，可批量导出", 0),
          ("regrade", "改分数后重新分档", "只调整分数时，已有结果马上重算", 0)]
PACKS = [{"name": "试用", "pay": 0, "points": 1500, "note": "约 300 份简历，新账号赠送"},
         {"name": "标准包", "pay": 500, "points": 5000, "note": "约 1000 份简历"},
         {"name": "进阶包", "pay": 2000, "points": 22000, "note": "多送 10%，约 4400 份"},
         {"name": "团队包", "pay": 5000, "points": 60000, "note": "多送 20%，约 12000 份"}]


@app.get("/api/billing")
def billing():
    with db.conn() as c:
        used = c.execute("SELECT COALESCE(SUM(points),0) FROM ledger").fetchone()[0]
        by = [dict(x) for x in c.execute("SELECT action, COUNT(*) n, SUM(points) p FROM ledger GROUP BY action")]
        month = c.execute("SELECT COALESCE(SUM(points),0) FROM ledger WHERE created>?", (time.time() - 30 * 86400,)).fetchone()[0]
        recent = [dict(x) for x in c.execute("SELECT l.action, l.points, l.created, j.title job FROM ledger l LEFT JOIN jobs j ON j.id=l.job_id "
                                             "ORDER BY l.created DESC LIMIT 50")]
    granted = int(db.settings().get("points_granted") or PACKS[0]["points"])
    return {"granted": granted, "used": used, "balance": granted - used, "month": month, "by": by, "recent": recent,
            "prices": [{"k": k, "name": n, "desc": d, "points": p} for k, n, d, p in PRICES], "packs": PACKS,
            "trial": {"max": TRIAL_MAX, "used": int(db.settings().get("trial_used") or 0)} if PUBLIC else None}


@app.get("/api/billing.csv")
def billing_csv():
    names = {k: n for k, n, _, _ in PRICES}
    with db.conn() as c:
        rows = c.execute("SELECT l.created, j.title, l.action, l.points, l.resume_id FROM ledger l LEFT JOIN jobs j ON j.id=l.job_id ORDER BY l.created").fetchall()
    lines = ["时间,职位,项目,点数,简历编号"] + [",".join([time.strftime("%Y-%m-%d %H:%M", time.localtime(r[0])), '"' + (r[1] or "").replace('"', "'") + '"',
                                                    names.get(r[2], r[2]), str(r[3]), r[4] or ""]) for r in rows]
    return StreamingResponse(io.BytesIO(("\ufeff" + "\n".join(lines)).encode("utf-8")), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('用量明细.csv')}"})


@app.get("/api/status")
def status():
    ps = providers()
    with db.conn() as c:
        led = c.execute("SELECT action, COUNT(*) n, SUM(points) p FROM ledger GROUP BY action").fetchall()
        recent = [db.row(x) for x in c.execute("SELECT * FROM ledger ORDER BY created DESC LIMIT 30").fetchall()]
    return {"mock": os.getenv("LLM_MOCK") == "1", "lan_ip": "" if PUBLIC else lan_ip(), "ai_ready": bool(ps), "public": PUBLIC,
            "trial": {"max": TRIAL_MAX, "used": int(db.settings().get("trial_used") or 0)} if PUBLIC else None,
            "usage": {"calls": USAGE.calls, "failures": USAGE.failures, "prompt_tokens": USAGE.prompt_tokens,
                      "completion_tokens": USAGE.completion_tokens, "cache_hits": USAGE.cache_hits,
                      "avg_sec": round(USAGE.seconds / USAGE.calls, 1) if USAGE.calls else None},
            "ledger": [dict(x) for x in led], "recent": recent}


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})  # 升级后不会拿到旧页面


app.mount("/static", StaticFiles(directory=STATIC), name="static")
