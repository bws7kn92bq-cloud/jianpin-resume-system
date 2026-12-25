"""SQLite 存储。text 是脱敏文本（给模型），info 是姓名/联系方式等（只给 HR 看）；原始文件在 files.py 管的目录里。"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid

DB_PATH = os.getenv("JIANPIN_DB", os.path.join(os.path.dirname(__file__), "..", "data", "jianpin.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, title TEXT, jd TEXT, profile TEXT, calibration TEXT DEFAULT '[]',
  version INTEGER DEFAULT 1, created REAL);
CREATE TABLE IF NOT EXISTS resumes (id TEXT PRIMARY KEY, job_id TEXT, seq INTEGER, filename TEXT, how TEXT, text TEXT,
  hidden TEXT, status TEXT, error TEXT, result TEXT, assessment TEXT, profile_version INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS hr_labels (job_id TEXT, rater TEXT, resume_id TEXT, tier TEXT, top5 INTEGER DEFAULT 0,
  PRIMARY KEY (job_id, rater, resume_id));
CREATE TABLE IF NOT EXISTS ledger (task_id TEXT PRIMARY KEY, job_id TEXT, resume_id TEXT, action TEXT, points INTEGER,
  detail TEXT, created REAL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, action TEXT, detail TEXT, created REAL);
CREATE TABLE IF NOT EXISTS mailbox (id INTEGER PRIMARY KEY CHECK (id=1), host TEXT, port INTEGER, user TEXT, password TEXT,
  last_check REAL);
CREATE TABLE IF NOT EXISTS mail_seen (job_id TEXT, key TEXT, created REAL, PRIMARY KEY (job_id, key));
CREATE TABLE IF NOT EXISTS shares (token TEXT PRIMARY KEY, job_id TEXT, resume_ids TEXT, note TEXT, created REAL);
CREATE TABLE IF NOT EXISTS notices (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, text TEXT, link TEXT, created REAL,
  read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS mailboxes (id TEXT PRIMARY KEY, provider TEXT, host TEXT, port INTEGER, user TEXT UNIQUE, password TEXT,
  enabled INTEGER DEFAULT 1, last_check REAL, last_uid INTEGER DEFAULT 0, uidvalidity INTEGER DEFAULT 0, last_error TEXT, created REAL);
"""

# 旧库自动补列
MIGRATE = {
    "resumes": {
        "sha": "TEXT",             # 原件内容指纹：同一职位重复上传同一个文件只收一次
        "review": "TEXT",          # HR 对整份结果的复核：ok=判得对 / wrong=判错了
        "stage": "TEXT DEFAULT 'screen'",  # 招聘阶段，见 main.STAGES；淘汰 = rejected
        "reject_reason": "TEXT",
        "stage_at": "REAL",
        "seen": "INTEGER DEFAULT 0",       # HR 是否打开看过
        "source": "TEXT DEFAULT 'upload'",  # upload / mail
        "mail_subject": "TEXT",
        "hm_verdict": "TEXT",       # 用人部门反馈：pass / hold / reject
        "hm_note": "TEXT",
        "hm_at": "REAL",
        "info": "TEXT",             # 姓名、联系方式、最近公司、学历等，规则提取，只给 HR 看，不发给模型
        "note": "TEXT",             # HR 备注
        "channel": "TEXT",          # 招聘渠道，见 mailbox.CHANNELS
        "mailbox_id": "TEXT",
        "mail_from": "TEXT",
    },
    "jobs": {"mail_keywords": "TEXT DEFAULT ''", "meta": "TEXT DEFAULT '{}'", "status": "TEXT DEFAULT 'open'"},
    "shares": {"full": "INTEGER DEFAULT 0"},  # 1 = 附带原始简历（含姓名、联系方式）
    "mailbox": {"last_uid": "INTEGER DEFAULT 0", "last_error": "TEXT"},
}


def conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        for table, add in MIGRATE.items():
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, typ in add.items():
                if col not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        # 旧版只有一个邮箱：搬到多邮箱表
        for m in c.execute("SELECT * FROM mailbox").fetchall():
            c.execute("INSERT OR IGNORE INTO mailboxes(id,provider,host,port,user,password,last_check,last_uid,last_error,created) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?)", (new_id(), "", m["host"], m["port"], m["user"], m["password"], m["last_check"],
                                                       m["last_uid"] or 0, m["last_error"], time.time()))
        c.execute("DELETE FROM mailbox")
        # 旧版的初试/复试/Offer/待入职/已入职 合并为「面试库」
        c.execute("UPDATE resumes SET stage='interview' WHERE stage IN ('interview1','interview2','offer','onboard','hired')")
    try:
        os.chmod(DB_PATH, 0o600)  # 里面有邮箱授权码和联系方式
    except OSError:
        pass


SETTING_DEFAULTS = {"company": "", "user_name": "HR", "auto_fetch": "1", "interval_min": "15", "daily_cap": "200"}


def settings() -> dict:
    with conn() as c:
        s = dict(c.execute("SELECT key, value FROM settings").fetchall())
    return {**SETTING_DEFAULTS, **s}


def set_settings(d: dict):
    with conn() as c:
        c.executemany("INSERT OR REPLACE INTO settings VALUES (?,?)", [(k, str(v)) for k, v in d.items()])


def notify(kind: str, text: str, link: str = ""):
    with conn() as c:
        c.execute("INSERT INTO notices(kind,text,link,created) VALUES (?,?,?,?)", (kind, text, link, time.time()))


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def row(r):
    if r is None:
        return None
    d = dict(r)
    for k in ("profile", "calibration", "hidden", "result", "assessment", "detail", "info", "meta"):
        if k in d and isinstance(d[k], str) and d[k][:1] in "[{":
            d[k] = json.loads(d[k])
    return d


def j(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def audit(job_id, action, detail=None):
    with conn() as c:
        c.execute("INSERT INTO audit(job_id, action, detail, created) VALUES (?,?,?,?)",
                  (job_id, action, j(detail or {}), time.time()))


# 计费：1 点 = 0.10 元。成功才记账；task_id 幂等，同一任务不会重复扣点。
PRICE = {"parse": 2, "screen": 3, "chat": 2}


def charge(task_id: str, job_id: str, resume_id: str | None, action: str, detail=None) -> bool:
    with conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO ledger VALUES (?,?,?,?,?,?,?)",
                        (task_id, job_id, resume_id, action, PRICE[action], j(detail or {}), time.time()))
        return cur.rowcount == 1
