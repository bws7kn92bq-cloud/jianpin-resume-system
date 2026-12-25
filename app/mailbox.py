"""从招聘邮箱收简历（IMAP，只读，支持多个邮箱）。

招聘网站可以把候选人简历转发到邮箱，这里用客户自己的授权码登录 IMAP，取出简历附件，认出来自哪个渠道，
交给现有的解析 → 脱敏 → 初筛流程。只用 BODY.PEEK 读取，不改已读状态、不删邮件、不发邮件。
"""
from __future__ import annotations

import datetime as dt
import email
import hashlib
import imaplib
import re
import ssl
import subprocess
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parseaddr

from .parse import IMG_EXT

# 可接入的邮箱。domains = 邮箱后缀；mx = 企业域名的 MX 记录特征（用来自动认出企业邮箱）
PROVIDERS = [
    {"k": "qq", "name": "QQ 邮箱", "host": "imap.qq.com", "domains": ["qq.com", "foxmail.com", "vip.qq.com"], "mx": [],
     "how": "网页版 QQ 邮箱 → 设置 → 账号 → 开启 IMAP/SMTP 服务 → 手机验证后得到授权码"},
    {"k": "163", "name": "网易 163", "host": "imap.163.com", "domains": ["163.com"], "mx": [],
     "how": "网页版邮箱 → 设置 → POP3/SMTP/IMAP → 开启 IMAP/SMTP 服务 → 新增授权密码"},
    {"k": "126", "name": "网易 126", "host": "imap.126.com", "domains": ["126.com"], "mx": [],
     "how": "网页版邮箱 → 设置 → POP3/SMTP/IMAP → 开启 IMAP/SMTP 服务 → 新增授权密码"},
    {"k": "yeah", "name": "网易 yeah", "host": "imap.yeah.net", "domains": ["yeah.net"], "mx": [],
     "how": "网页版邮箱 → 设置 → POP3/SMTP/IMAP → 开启 IMAP/SMTP 服务 → 新增授权密码"},
    {"k": "exmail", "name": "腾讯企业邮箱", "host": "imap.exmail.qq.com", "domains": [], "mx": ["mxbiz1.qq.com", "mxbiz2.qq.com", "exmail.qq.com"],
     "how": "网页版企业邮箱 → 设置 → 客户端设置 → 开启 IMAP；开了安全登录的，生成客户端专用密码"},
    {"k": "ali", "name": "阿里企业邮箱", "host": "imap.qiye.aliyun.com", "domains": [], "mx": ["mxhichina.com", "qiye.aliyun.com"],
     "how": "网页版企业邮箱 → 设置 → 账户与安全 → 开启 IMAP；开了二次验证的，生成三方客户端安全密码"},
    {"k": "qiye163", "name": "网易企业邮箱", "host": "imap.qiye.163.com", "domains": [], "mx": ["mxmail.netease.com", "qiye163mx", "ym.163.com"],
     "how": "网页版企业邮箱 → 设置 → 客户端设置 → 开启 IMAP → 生成客户端授权密码"},
    {"k": "feishu", "name": "飞书邮箱", "host": "imap.feishu.cn", "domains": [], "mx": ["feishu.cn"],
     "how": "飞书邮箱 → 设置 → 第三方客户端 → 开启 IMAP → 生成专用密码"},
    {"k": "aliyun", "name": "阿里云邮箱", "host": "imap.aliyun.com", "domains": ["aliyun.com"], "mx": [],
     "how": "网页版邮箱 → 设置 → 开启 IMAP，生成客户端授权码"},
    {"k": "139", "name": "移动 139", "host": "imap.139.com", "domains": ["139.com"], "mx": [],
     "how": "网页版邮箱 → 设置 → 账户 → 开启 IMAP → 生成授权码"},
    {"k": "189", "name": "电信 189", "host": "imap.189.cn", "domains": ["189.cn"], "mx": [],
     "how": "网页版邮箱 → 设置 → 开启 IMAP → 生成授权码"},
    {"k": "sina", "name": "新浪邮箱", "host": "imap.sina.com", "domains": ["sina.com", "sina.cn"], "mx": [],
     "how": "网页版邮箱 → 设置 → 客户端 POP/IMAP/SMTP → 开启 IMAP → 生成授权码"},
    {"k": "sohu", "name": "搜狐邮箱", "host": "imap.sohu.com", "domains": ["sohu.com"], "mx": [],
     "how": "网页版邮箱 → 设置 → POP3/SMTP/IMAP → 开启 IMAP → 生成独立密码"},
    {"k": "gmail", "name": "Gmail", "host": "imap.gmail.com", "domains": ["gmail.com"], "mx": ["google.com", "googlemail.com"],
     "how": "Google 账号 → 安全性 → 开启两步验证 → 生成应用专用密码。需要这台电脑能访问 Google"},
    {"k": "icloud", "name": "iCloud", "host": "imap.mail.me.com", "domains": ["icloud.com", "me.com"], "mx": ["icloud.com"],
     "how": "Apple 账户 → 登录与安全 → App 专用密码"},
    {"k": "other", "name": "其他邮箱", "host": "", "domains": [], "mx": [],
     "how": "在邮箱帮助中心搜索 IMAP，找到服务器地址和端口（一般是 993）"},
]
SPECIAL_HOST = {"sina.cn": "imap.sina.cn", "vip.163.com": "imap.vip.163.com", "vip.126.com": "imap.vip.126.com", "188.com": "imap.188.com",
                "vip.sina.com": "imap.vip.sina.com"}
KNOWN_HOSTS = {p["host"] for p in PROVIDERS} | set(SPECIAL_HOST.values())
# 微软邮箱已关闭密码登录（服务器返回 LOGINDISABLED），填授权码也连不上，直接说清楚
UNSUPPORTED = {"outlook.com", "hotmail.com", "live.com", "live.cn", "msn.com", "outlook.cn"}

# 招聘渠道：发件域名（含子域名）优先，其次主题/发件人名字里的渠道名（HR 手动转发的邮件）
CHANNELS = [
    {"k": "boss", "name": "BOSS直聘", "domains": ["zhipin.com", "bosszhipin.com", "kanzhun.com"], "words": ["boss直聘"]},
    {"k": "zhaopin", "name": "智联招聘", "domains": ["zhaopin.com", "zhaopin.cn", "zhaopin.com.cn"], "words": ["智联招聘"]},
    {"k": "51job", "name": "前程无忧", "domains": ["51job.com"], "words": ["前程无忧", "51job"]},
    {"k": "liepin", "name": "猎聘", "domains": ["liepin.com"], "words": ["猎聘"]},
    {"k": "lagou", "name": "拉勾", "domains": ["lagou.com"], "words": ["拉勾"]},
    {"k": "58", "name": "58同城", "domains": ["58.com"], "words": ["58同城"]},
    {"k": "ganji", "name": "赶集网", "domains": ["ganji.com"], "words": ["赶集网", "赶集直招"]},
    {"k": "shixiseng", "name": "实习僧", "domains": ["shixiseng.com"], "words": ["实习僧"]},
    {"k": "maimai", "name": "脉脉", "domains": ["maimai.cn"], "words": ["脉脉"]},
    {"k": "linkedin", "name": "领英", "domains": ["linkedin.com"], "words": ["linkedin", "领英"]},
    {"k": "dxy", "name": "丁香人才", "domains": ["dxy.cn", "jobmd.cn"], "words": ["丁香人才"]},
    {"k": "veryeast", "name": "最佳东方", "domains": ["veryeast.cn", "veryeast.com"], "words": ["最佳东方"]},
    {"k": "carjob", "name": "汽车人才网", "domains": ["carjob.com.cn"], "words": ["汽车人才网"]},
    {"k": "pcbjob", "name": "PCB人才网", "domains": ["pcbjob.com"], "words": ["pcb人才网"]},
    {"k": "bjx", "name": "北极星招聘", "domains": ["bjx.com.cn"], "words": ["北极星招聘"]},
    {"k": "dajie", "name": "大街网", "domains": ["dajie.com"], "words": ["大街网"]},
]
CHANNEL_NAME = {c["k"]: c["name"] for c in CHANNELS}

DOC_EXT = {".pdf", ".docx", ".doc", ".rtf", ".html", ".htm", ".mht", ".mhtml", ".wps", ".txt"}
MAX_SCAN = 500          # 一轮最多看 500 封，剩下的下一轮接着看，不会漏
MIN_IMG_BYTES = 30_000  # 小图片多半是签名/logo，不当简历
RESUME_WORDS = ["简历", "应聘", "投递", "求职", "候选人", "resume", "cv"]
RESUME_SIGNS = ["工作经历", "工作经验", "教育经历", "教育背景", "求职意向", "项目经历", "项目经验", "期望薪资", "毕业院校"]


class MailError(Exception):
    pass


# ------------------------------------------------------------------ 识别邮箱 / 渠道
def _mx(domain: str) -> str:
    """查企业域名的 MX 记录（系统自带 nslookup）；查不到返回空串。"""
    if not re.match(r"^[a-z0-9][a-z0-9.-]{1,80}\.[a-z]{2,20}$", domain):
        return ""
    try:
        r = subprocess.run(["nslookup", "-type=mx", domain], capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL)
        return " ".join(l.lower() for l in r.stdout.splitlines() if "mail exchanger" in l.lower())
    except (OSError, subprocess.TimeoutExpired):
        return ""


def detect(user: str) -> dict:
    """由邮箱地址认出类型和服务器。返回 {provider, host, error}。"""
    dom = user.strip().rsplit("@", 1)[-1].lower()
    if dom in UNSUPPORTED:
        return {"provider": "", "host": "", "error": "微软邮箱（Outlook / Hotmail）已关闭授权码登录，暂时接不了。可以在该邮箱里设置自动转发到 QQ、网易或企业邮箱，再绑定那个邮箱。"}
    if dom in SPECIAL_HOST:
        return {"provider": "sina" if "sina" in dom else "163", "host": SPECIAL_HOST[dom], "error": ""}
    for p in PROVIDERS:
        if dom in p["domains"]:
            return {"provider": p["k"], "host": p["host"], "error": ""}
    mx = _mx(dom)
    if "outlook.com" in mx:
        return {"provider": "", "host": "", "error": "这是微软 365 企业邮箱，已关闭授权码登录，暂时接不了。可以设置自动转发到其他邮箱再绑定。"}
    for p in PROVIDERS:
        if any(x in mx for x in p["mx"]):
            host = "imaphz.qiye.163.com" if p["k"] == "qiye163" and "hzmx" in mx else p["host"]
            return {"provider": p["k"], "host": host, "error": ""}
    return {"provider": "", "host": "", "error": ""}


def channel_of(sender: str, subject: str) -> str:
    name, addr = parseaddr(sender or "")
    dom = addr.rsplit("@", 1)[-1].lower().strip(">") if "@" in addr else ""
    for c in CHANNELS:
        if any(dom == d or dom.endswith("." + d) for d in c["domains"]):
            return c["k"]
    s = norm(name + " " + (subject or ""))
    for c in CHANNELS:
        if any(norm(w) in s for w in c["words"]):
            return c["k"]
    return ""


def _from_channel_domain(sender: str) -> bool:
    return bool(channel_of(re.sub(r"^.*<", "<", sender or ""), ""))


# ------------------------------------------------------------------ 连接
def _dec(s) -> str:
    if not s:
        return ""
    try:
        return str(make_header(decode_header(s)))
    except Exception:
        return str(s)


def _ctx() -> ssl.SSLContext:
    return ssl.create_default_context()  # 校验证书，授权码不会发给假服务器


def connect(host: str, port: int, user: str, password: str) -> imaplib.IMAP4_SSL:
    try:
        m = imaplib.IMAP4_SSL(host, port or 993, ssl_context=_ctx(), timeout=20)
    except ssl.SSLCertVerificationError:
        raise MailError(f"{host} 的安全证书校验不通过，已停止连接。请检查服务器地址，或确认网络没有被代理拦截")
    except Exception as e:
        raise MailError(f"连不上邮箱服务器 {host}:{port or 993}（{str(e)[:60]}）。请检查服务器地址和网络")
    try:
        if "LOGINDISABLED" in (m.capabilities or ()):
            raise MailError(f"{host} 不允许用授权码登录，暂时接不了这个邮箱")
        try:
            m.login(user, password)
        except imaplib.IMAP4.abort as e:
            raise MailError(f"邮箱服务器断开了连接，请稍后再试（{_dec(str(e))[:60]}）")
        except imaplib.IMAP4.error as e:
            raise MailError("登录失败：请确认已开启 IMAP，并填写授权码而不是登录密码（" + _clean(e) + "）")
        except UnicodeError:
            raise MailError("授权码里有中文或全角字符，请重新复制")
        # 163/126 等网易邮箱要求先发 ID，否则 SELECT 报 Unsafe Login
        try:
            imaplib.Commands.setdefault("ID", ("NONAUTH", "AUTH", "SELECTED"))
            m._simple_command("ID", '("name" "jianpin" "version" "1.0")')
        except Exception:
            pass
        try:
            typ, d = m.select("INBOX", readonly=True)
        except imaplib.IMAP4.error as e:
            raise MailError("登录成功，但打不开收件箱（" + _clean(e) + "）")
        if typ != "OK":
            raise MailError("登录成功，但打不开收件箱（" + _clean(d) + "）。网易邮箱请在设置里确认 IMAP 服务已开启")
        return m
    except MailError:
        try:
            m.shutdown()
        except Exception:
            pass
        raise
    except OSError as e:
        try:
            m.shutdown()
        except Exception:
            pass
        raise MailError(f"和邮箱服务器通信中断（{str(e)[:60]}），请稍后再试")


def _clean(e) -> str:
    if isinstance(e, Exception) and e.args:
        e = e.args[0]
    if isinstance(e, list):
        e = e[0] if e else b""
    if isinstance(e, bytes):
        for enc in ("utf-8", "gb18030"):
            try:
                e = e.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    return str(e)[:80]


def _uidvalidity(m) -> int:
    try:
        v = m.response("UIDVALIDITY")[1]
        return int(v[0]) if v and v[0] else 0
    except Exception:
        return 0


# ------------------------------------------------------------------ 取简历
def _body_text(msg: Message) -> tuple[str, str]:
    """返回 (html, plain) 正文。"""
    html = plain = ""
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ct = part.get_content_type()
        if ct not in ("text/html", "text/plain"):
            continue
        raw = part.get_payload(decode=True) or b""
        cs = part.get_content_charset() or "utf-8"
        try:
            s = raw.decode(cs, errors="ignore")
        except LookupError:
            s = raw.decode("gb18030", errors="ignore")
        if ct == "text/html" and not html:
            html = s
        elif ct == "text/plain" and not plain:
            plain = s
    return html, plain


def resume_files(msg: Message, subject: str, channel: bool = False) -> list[tuple[str, bytes]]:
    """从一封邮件里取出可能是简历的文件。没有附件时，正文像简历（主题含「简历」，或来自招聘网站且有简历字样）就把正文当一份。"""
    out = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        name = _dec(part.get_filename() or part.get_param("name") or "")
        if not name:
            continue
        ext = name[name.rfind("."):].lower() if "." in name else ""
        data = part.get_payload(decode=True) or b""
        if ext in DOC_EXT or (ext in IMG_EXT and len(data) >= MIN_IMG_BYTES):
            out.append((name, data))
    if not out and ("简历" in subject or channel):
        html, plain = _body_text(msg)
        body = html or plain
        text = re.sub(r"<[^>]+>|\s", "", body)
        signs = sum(w in text for w in RESUME_SIGNS) + bool(re.search(r"(?:19|20)\d{2}[./年-]\d{1,2}月?[-–—~至到]+(?:(?:19|20)\d{2}|至今|今)", text))
        if len(text) > 200 and (signs >= 2 if channel else True):  # 招聘网站的营销/通知邮件不会被当成简历
            safe = re.sub(r'[\\/:*?"<>|\s]+', "_", subject)[:60] or "邮件正文"
            out.append((safe + (".html" if html else ".txt"), body.encode("utf-8")))
    return out


def norm(s: str) -> str:
    """主题匹配前去掉空格和标点：「Java 后端」和「【Java后端】」视为同一个词。"""
    return re.sub(r"[\s·\-_/|｜（）()【】\[\]:：,，]+", "", s or "").lower()


def fetch(host: str, port: int, user: str, password: str, words: list[str], days: int = 7, after_uid: int = 0,
          uidvalidity: int = 0) -> dict:
    """取邮件里的简历文件：after_uid>0 时只看比它新的邮件，否则看最近 days 天。
    从旧到新看，一轮最多 MAX_SCAN 封；没看完 more=True，下一轮从 max_uid 接着看。
    主题含 words 里任一词、或发件人是招聘网站，才下载正文。
    服务器的 UIDVALIDITY 变了（邮箱重建），旧编号作废，自动退回按天数看（靠内容去重，不会重复收）。

    返回 {scanned, matched, max_uid, uidvalidity, more, files:[{subject, sender, date, filename, data, key, channel}]}
    """
    words = [w for w in (norm(x) for x in words) if len(w) >= 2]
    m = connect(host, port, user, password)
    try:
        uv = _uidvalidity(m)
        if uidvalidity and uv and uv != uidvalidity:
            after_uid = 0
        if after_uid:
            typ, data = m.uid("SEARCH", None, "UID", f"{after_uid + 1}:*")
        else:
            since = dt.date.today() - dt.timedelta(days=max(1, days))
            mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][since.month - 1]
            typ, data = m.uid("SEARCH", None, "SINCE", f"{since.day:02d}-{mon}-{since.year}")
        if typ != "OK":
            raise MailError("邮箱服务器拒绝了查询：" + _clean(data))
        allu = sorted(int(u) for u in (data[0] or b"").split() if int(u) > after_uid)
        uids = allu[:MAX_SCAN]
        matched, files = 0, []
        for uid in uids:
            uid = str(uid)
            typ, hd = m.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE MESSAGE-ID)])")
            if typ != "OK" or not hd or not isinstance(hd[0], tuple):
                continue
            h = email.message_from_bytes(hd[0][1])
            subject, sender = _dec(h["Subject"]), _dec(h["From"])
            chan_mail = _from_channel_domain(sender)
            if words and not chan_mail and not any(w in norm(subject) for w in words):
                continue
            matched += 1
            typ, full = m.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ != "OK" or not full or not isinstance(full[0], tuple):
                continue
            msg = email.message_from_bytes(full[0][1])
            ch = channel_of(sender, subject)
            for name, blob in resume_files(msg, subject, chan_mail):
                files.append({"subject": subject, "sender": sender, "date": _dec(h["Date"]), "filename": name, "data": blob,
                              "key": hashlib.sha1(blob).hexdigest(), "channel": ch})
        return {"scanned": len(uids), "matched": matched, "max_uid": max(uids + [after_uid]), "uidvalidity": uv,
                "more": len(allu) > len(uids), "files": files}
    except (imaplib.IMAP4.error, OSError) as e:
        raise MailError(f"收取过程中断（{_clean(e)}），下次会自动重试")
    finally:
        try:
            m.logout()
        except Exception:
            pass
