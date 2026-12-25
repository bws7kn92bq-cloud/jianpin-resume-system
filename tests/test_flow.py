"""收简历 → 自动归岗位 → 待分配 → 阶段推进 → 推荐用人部门 → 反馈 的端到端测试。
假 IMAP 服务器 + 离线模型，不花钱。运行：PYTHONPATH=. uv run python -W ignore tests/test_flow.py"""
import glob, os, sys, tempfile, time
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate

os.environ.update(LLM_MOCK="1", JIANPIN_NO_MAIL_LOOP="1", JIANPIN_DB=tempfile.mktemp(suffix=".db"),
                  LLM_CACHE_DIR=tempfile.mkdtemp())  # 不碰正式缓存：清空接口会删缓存，删了就要重新花钱
import imaplib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDFS = sorted(glob.glob(f"{ROOT}/data/real/简历库_去重/*.pdf"))
PDF2, PDF3 = (open(p, "rb").read() for p in PDFS[1:3])


def make_pdf(lines):
    import fitz
    d = fitz.open(); pg = d.new_page()
    for i, l in enumerate(lines):
        pg.insert_text((60, 70 + i * 24), l, fontname="china-s", fontsize=12)
    return d.tobytes()


PDF = make_pdf(["张三", "男 | 29岁 | 13912345678 | zhangsan@example.com", "求职意向：Java 后端开发工程师", "工作经历",
                "2019.07 - 至今　杭州示例网络科技有限公司　Java开发工程师", "负责订单系统，使用 Spring Boot、MySQL、Redis，接口耗时从 800ms 降到 200ms。",
                "教育背景", "2015.09 - 2019.06　杭州电子科技大学　软件工程　本科"])
DOCX = open(sorted(glob.glob(f"{ROOT}/data/real/简历库_去重/*.docx"))[0], "rb").read()


def mail(subject, atts=(), html=None, sender="BOSS直聘 <noreply@notice.zhipin.com>"):
    m = MIMEMultipart()
    m["Subject"] = Header(subject, "gbk").encode()  # 国内邮箱常见：GBK + RFC2047
    m["From"] = sender
    m["Date"] = formatdate()
    m.attach(MIMEText(html or "您好，附件是候选人简历。", "html" if html else "plain", "utf-8"))
    for name, data, sub in atts:
        p = MIMEApplication(data, _subtype=sub)
        p.add_header("Content-Disposition", "attachment", filename=("gbk", "", name))
        m.attach(p)
    return m.as_bytes()


BODY = "<html><body><h2>王五的简历</h2><p>求职意向：Java 后端开发工程师</p>" + \
    "<p>2019.07-至今 某电商公司 Java 开发工程师，负责订单系统，使用 Spring Boot、MySQL、Redis。</p>" * 4 + "</body></html>"
MAILS = [
    mail("【Java后端开发工程师】张三 | 5年 | BOSS直聘", [("张三简历.pdf", PDF, "pdf")]),
    mail("转发：【Java后端开发工程师】张三 | 5年", [("张三简历(1).pdf", PDF, "pdf")]),        # 同一份文件
    mail("【出纳】李四 | 3年", [("李四.docx", DOCX, "octet-stream")]),                       # 归到出纳
    mail("您收到一份新简历", [("候选人简历.pdf", PDF2, "pdf")]),                              # 认不出岗位 → 待分配
    mail("Java 后端开发工程师 王五的简历", html=BODY),                                        # 无附件，正文即简历
    mail("【Java后端开发工程师】赵六", [("logo.png", b"\x89PNG" + b"0" * 500, "png"), ("作品.zip", b"PK..", "zip")]),
    mail("【Java后端开发工程师】坏文件", [("损坏.pdf", b"%PDF-1.4 broken", "pdf")]),
    mail("下周例会通知", [("议程.pdf", PDF3, "pdf")], sender="行政 <admin@corp.example>"),                                         # 主题无关 → 不下载
]


BOXES = {"hr@qq.com": {"host": "imap.qq.com", "pw": "rightcode", "mails": MAILS, "uv": 1},
         "hr2@163.com": {"host": "imap.163.com", "pw": "code163", "mails": [], "uv": 1}}
HOSTS, DOWN = set(), set()


class FakeIMAP:
    capabilities = ("IMAP4REV1",)
    def __init__(self, host, port=993, ssl_context=None, timeout=None):
        assert ssl_context and ssl_context.verify_mode, "必须校验服务器证书"
        HOSTS.add(host)
        self.host = host
        if host in DOWN or host not in {b["host"] for b in BOXES.values()}:
            raise OSError("unknown host")
        if host == "imap.nologin.example":
            self.capabilities = ("IMAP4REV1", "LOGINDISABLED")
    def login(self, u, p):
        b = BOXES.get(u)
        if not b or b["host"] != self.host or p != b["pw"]:
            raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Login fail")
        self.box = b
        return "OK", [b""]
    def _simple_command(self, *a): return "OK", [b""]
    def response(self, code): return code, [str(self.box["uv"]).encode()]
    def select(self, box, readonly=False):
        assert readonly, "必须只读打开收件箱"
        return "OK", [b"1"]
    def uid(self, cmd, *args):
        mails = self.box["mails"]
        if cmd == "SEARCH":
            if args[1] == "UID":   # n:* —— 和真服务器一样，没有新邮件时仍返回最后一封
                lo = int(args[2].split(":")[0])
                ids = [i for i in range(1, len(mails) + 1) if i >= lo] or [len(mails)]
            else:
                ids = range(1, len(mails) + 1)
            return "OK", [" ".join(map(str, ids)).encode()]
        uid, what = args
        assert "PEEK" in what, "必须用 BODY.PEEK，不改已读状态"
        raw = mails[int(uid) - 1]
        if "HEADER.FIELDS" in what:
            raw = raw.split(b"\n\n", 1)[0] + b"\n\n"
        else:
            FETCHED.append(int(uid))
        return "OK", [(b"1 (UID " + str(uid).encode() + b" BODY[] {%d}" % len(raw), raw), b")"]
    def logout(self): return "BYE", [b""]
    def shutdown(self): pass


FETCHED = []
imaplib.IMAP4_SSL = FakeIMAP
sys.path.insert(0, ROOT)
from fastapi.testclient import TestClient  # noqa: E402
from app import db, files, info, mailbox, main  # noqa: E402
REAL_MX = mailbox._mx
mailbox._mx = lambda d: MXS.get(d, "")   # 测试里不查真 DNS
MXS = {}

ok = True
def check(cond, msg):
    global ok
    print(("  ✓ " if cond else "  ✗ ") + msg); ok &= bool(cond)

def wait(cl, jid):
    for _ in range(60):
        d = cl.get(f"/api/jobs/{jid}/results").json()
        if not d["counts"]["pending"] and not d["counts"]["screening"]:
            return d
        time.sleep(0.25)
    return d

def mkjob(title):
    jid = db.new_id()
    prof = {"title": title, "criteria": [{"id": "c1", "text": "3 年以上相关经验", "type": "core", "weight": 3, "rubric": {}}]}
    with db.conn() as c:
        c.execute("INSERT INTO jobs(id,title,jd,profile,created) VALUES (?,?,?,?,?)", (jid, title, "jd", db.j(prof), time.time()))
    return jid

with TestClient(main.app) as cl:
    java, cash = mkjob("Java 后端开发工程师（电商交易方向）"), mkjob("出纳")

    print("认邮箱：每一种展示出来的邮箱都能认出服务器")
    meta = cl.get("/api/mail/meta").json()
    for p in mailbox.PROVIDERS:
        for dom in p["domains"]:
            d = cl.post("/api/mailboxes/detect", json={"user": f"HR@{dom.upper()}"}).json()
            check(d["provider"] == p["k"] and d["host"] == mailbox.SPECIAL_HOST.get(dom, p["host"]), f"{dom} → {d['host']}")
        for k, mx in enumerate(p["mx"]):
            MXS[f"corp{k}.example"] = f"corp.example mail exchanger = 10 {mx}."
            d = mailbox.detect(f"hr@corp{k}.example")
            check(d["provider"] == p["k"] and not d["error"], f"企业域名 MX {mx} → {p['name']}")
    MXS["m365.example"] = "x mail exchanger = 0 m365-example.mail.protection.outlook.com."
    check(all(mailbox.detect(u)["error"] for u in ("a@outlook.com", "a@hotmail.com", "a@m365.example")), "微软邮箱直接说明接不了")
    check(mailbox.detect("a@unknown.example") == {"provider": "", "host": "", "error": ""}, "认不出的企业域名 → 让 HR 选类型")
    check(len(meta["providers"]) == len(mailbox.PROVIDERS) and "host" in meta["providers"][0], f"展示 {len(meta['providers'])} 种邮箱")

    print("认渠道：每一个展示出来的渠道都能认出来")
    for c in mailbox.CHANNELS:
        check(all(mailbox.channel_of(f"通知 <a@mail.{d}>", "x") == c["k"] for d in c["domains"])
              and all(mailbox.channel_of("张三 <z@corp.example>", f"转发：{w}的简历") == c["k"] for w in c["words"]), c["name"])
    check(mailbox.channel_of("x <a@notzhipin.com>", "") == "" and mailbox.channel_of("", "") == "", "相似域名不会误认")

    print("绑定邮箱")
    check(cl.post("/api/mail/sync").status_code == 400, "未绑定时收取 → 400")
    add = lambda **k: cl.post("/api/mailboxes", json=k)
    r = add(user="hr@qq.com", password="wrong")
    check(r.status_code == 400 and "授权码" in r.json()["detail"], "授权码错误 → 提示授权码")
    check(cl.get("/api/mailboxes").json() == [], "登录失败不保存")
    check(add(user="hr@outlook.com", password="x").status_code == 400, "微软邮箱 → 400")
    check(add(user="hr@unknown.example", password="x").status_code == 400, "认不出且没选类型 → 400")
    BOXES["hr@nologin.example"] = {"host": "imap.nologin.example", "pw": "x", "mails": [], "uv": 1}
    r = add(user="hr@nologin.example", password="x", host="imap.nologin.example")
    check(r.status_code == 400 and "授权码登录" in r.json()["detail"], "服务器不许授权码登录 → 说清楚")
    r = add(user="HR@qq.com", password="right code", provider="163")  # 授权码带空格；类型选错
    check(r.status_code == 200 and r.json()["host"] == "imap.qq.com" and r.json()["provider"] == "qq", "按地址认出 QQ，选错类型也没关系；授权码空格自动去掉")
    qq = r.json()["id"]
    check(add(user="hr@qq.com", password="rightcode").status_code == 409, "重复绑定 → 409")
    check("rightcode" not in cl.get("/api/mailboxes").text and "password" not in cl.get("/api/mailboxes").text, "列表不返回授权码")
    HOSTS.clear()
    r = cl.put(f"/api/mailboxes/{qq}", json={"host": "evil.example"})
    check(r.status_code == 400 and not HOSTS, "改服务器必须重填授权码，不会把旧授权码发给新地址")

    print("第一次收取：按主题自动归岗位")
    r = cl.post("/api/mail/sync").json(); print("   ", r)
    jobs = {j["title"]: j["n"] for j in r["jobs"]}
    check(r["matched"] == 7 and 8 not in FETCHED, "主题无关的「例会通知」不下载正文")
    check(r["duplicate"] == 1, "同一 PDF 转发两次只收一次")
    check(jobs.get("Java 后端开发工程师（电商交易方向）") == 2 and jobs.get("出纳") == 1,
          "Java 岗 2 份（张三、王五正文；坏文件不计），出纳岗 1 份 —— 岗位名带括号也能匹配")
    check(r["inbox"] == 1, "认不出岗位的 1 份进待分配")
    d = wait(cl, java)
    check(d["counts"]["done"] == 2 and d["counts"]["failed"] == 1, "Java 岗自动初筛完成 2 份，坏文件标为失败")
    check(all(x["source"] == "mail" and x["mail_subject"] and x["channel"] == "boss" for x in d["resumes"]), "记录来源、邮件主题和渠道 = BOSS直聘")
    zs = next(x for x in d["resumes"] if "张三" in x["filename"])
    check(zs["info"].get("name") == "张三", "HR 能看到姓名")
    with db.conn() as c:
        t = c.execute("SELECT text FROM resumes WHERE id=?", (zs["id"],)).fetchone()[0]
    check("张三" not in t and (zs["info"].get("phone") or "—") not in t, "给模型的文字里没有姓名和电话")
    v = cl.get(f"/api/resumes/{zs['id']}/view").json()
    check(v["has_file"] and v["pages"] and v["pages"][0]["w"] > 0, f"原简历 {len(v['pages'])} 页")
    r = cl.get(f"/api/resumes/{zs['id']}/page/1.png")
    check(r.status_code == 200 and r.content[:4] == b"\x89PNG", "逐页出图")
    check(cl.get(f"/api/resumes/{zs['id']}/page/99.png").status_code == 404, "没有的页 → 404")
    r = cl.get(f"/api/resumes/{zs['id']}/file")
    check(r.content == PDF and r.headers["content-disposition"].startswith("attachment"), "下载的就是原件")
    check(cl.get("/api/resumes/..%2f..%2fx/file").status_code == 404, "路径穿越 → 404")
    ww = next(x for x in d["resumes"] if "王五" in x["filename"])
    check(cl.get(f"/api/resumes/{ww['id']}/view").json()["pages"], "正文简历也有预览")
    r = cl.put(f"/api/resumes/{zs['id']}/info", json={"phone": "13800000000", "note": "周三再联系"}).json()
    check(r["info"]["phone"] == "13800000000" and r["info"]["name"] == "张三" and r["note"] == "周三再联系", "HR 可改识别错的信息、写备注")
    inbox = cl.get("/api/inbox").json()
    check(len(inbox) == 1 and inbox[0]["status"] == "inbox", "待分配 1 份，未初筛")
    with db.conn() as c:
        check(c.execute("SELECT COUNT(*) FROM ledger WHERE resume_id=?", (inbox[0]["id"],)).fetchone()[0] == 0,
              "待分配的简历不扣点")
    n = cl.get("/api/notices").json()
    check(n["unread"] == 1 and "4 份新简历" in n["items"][0]["text"] and "待分配 1 份" in n["items"][0]["text"],
          f"生成通知：{n['items'][0]['text']}")

    print("第二次收取：只看新邮件")
    FETCHED.clear()
    r = cl.post("/api/mail/sync").json()
    check(r["scanned"] == 0 and r["new"] == 0 and not FETCHED, f"没有新邮件就什么都不下载：{r}")
    MAILS.append(mail("【Java后端开发工程师】钱七", [("钱七.pdf", PDF3, "pdf")]))
    cl.put("/api/settings", json={"daily_cap": 2})
    r = cl.post("/api/mail/sync").json()
    check(r["scanned"] == 1 and r["new"] == 1 and r["capped"] == 1 and r["inbox"] == 1,
          "新来 1 封；Java 岗今天已自动初筛 2 份达到上限 → 放进待分配，不自动花钱")

    print("多个邮箱")
    BOXES["hr2@163.com"]["mails"] += [mail("张三 简历", [("张三.pdf", PDF, "pdf")], sender="张三 <z@x.example>"),
                                      mail("【出纳】孙八", [("孙八.pdf", PDF2 + b"\n%2", "pdf")], sender="智联招聘 <a@service.zhaopin.com>")]
    m2 = add(user="hr2@163.com", password="code163").json()["id"]
    r = cl.post("/api/mail/sync").json()
    check(r["duplicate"] == 1 and r["new"] == 1, "两个邮箱都收到的同一份只收一次，新的照收")
    d2 = wait(cl, cash)
    check(any(x["channel"] == "zhaopin" for x in d2["resumes"]), "渠道 = 智联招聘")
    ms = {x["user"]: x for x in cl.get("/api/mailboxes").json()}
    check(ms["hr2@163.com"]["received"] == 1 and ms["hr@qq.com"]["received"] >= 5, "每个邮箱收了多少份分开统计")
    DOWN.add("imap.163.com")
    MAILS.append(mail("【出纳】周九", [("周九.pdf", PDF3 + b"\n%9", "pdf")]))
    r = cl.post("/api/mail/sync").json()
    check(r["new"] == 1 and len(r["errors"]) == 1, "一个邮箱连不上，另一个照常收")
    n1 = len(cl.get("/api/notices").json()["items"]); cl.post("/api/mail/sync"); n2 = len(cl.get("/api/notices").json()["items"])
    check(n1 == n2 and {x["user"]: x["last_error"] for x in cl.get("/api/mailboxes").json()}["hr2@163.com"], "同样的错误只提醒一次，列表里标出异常")
    DOWN.clear()
    cl.put(f"/api/mailboxes/{m2}", json={"enabled": False}); HOSTS.clear(); cl.post("/api/mail/sync")
    check("imap.163.com" not in HOSTS, "停用的邮箱不收")
    cl.put(f"/api/mailboxes/{m2}", json={"enabled": True})
    BOXES["hr@qq.com"]["uv"] = 2; FETCHED.clear()
    r = cl.post("/api/mail/sync", json={"id": qq}).json()
    check(r["scanned"] == len(MAILS) and r["new"] == 0 and r["duplicate"] >= 6, f"邮箱编号重置后自动重看，不重复收：{r['duplicate']} 份重复")
    old, mailbox.MAX_SCAN = mailbox.MAX_SCAN, 2
    BOXES["hr2@163.com"]["mails"] += [mail(f"简历 {i}", [(f"候选{i}.txt", ("工作经历 " + str(i) * 5 + " 某公司会计 负责总账 " * 20).encode(), "plain")]) for i in range(5)]
    r = cl.post("/api/mail/sync", json={"id": m2}).json()
    check(r["scanned"] == 5 and r["inbox"] == 5, "邮件多时分几轮收完，不漏")
    mailbox.MAX_SCAN = old
    r = cl.post("/api/mail/sync", json={"id": m2, "days": 30}).json()
    check(r["scanned"] == 7 and r["new"] == 0, "导入最近 30 天：重复的不再收")
    extra = [x["id"] for x in cl.get("/api/inbox").json() if x["filename"].startswith("候选") and x["filename"].endswith(".txt")]
    gone = extra[0]
    check(files.orig(gone), "待分配的也存了原件")
    cl.post("/api/inbox/discard", json={"ids": extra})
    check(not files.orig(gone), "删除待分配时原件一起删")
    cl.delete(f"/api/mailboxes/{m2}")
    check([x["user"] for x in cl.get("/api/mailboxes").json()] == ["hr@qq.com"], "解绑一个不影响另一个")

    print("待分配 → 分配到岗位")
    ids = [x["id"] for x in cl.get("/api/inbox").json()]
    r = cl.post("/api/inbox/assign", json={"ids": ids[:1], "job_id": java}).json()
    check(r["n"] == 1, "分配 1 份到 Java 岗")
    r = cl.post("/api/inbox/discard", json={"ids": ids[1:]}).json()
    check(r["n"] == 2 and cl.get("/api/inbox").json() == [], "另 2 份删除，待分配清空")
    d = wait(cl, java)
    check(d["counts"]["done"] == 3, "分配后自动初筛")

    print("首页待办 & 已读")
    t = cl.get("/api/todo").json()["todo"]
    check(t["unseen"] == 3 and t["screen"] == 5 and t["inbox"] == 0, "初筛 5 份（Java 3 + 出纳 2），其中前面打开过 2 份，未查看 3 份")
    done = [x for x in d["resumes"] if x["status"] == "done"]
    cl.get(f"/api/resumes/{next(x for x in done if not x['seen'])['id']}")
    check(cl.get("/api/todo").json()["todo"]["unseen"] == 2, "打开一份后未查看 -1")

    lb = cl.get(f"/api/library?job={java}&stage=screen&sort=score").json()
    sc = [x["assessment"]["total"] for x in lb["items"] if x["status"] == "done"]
    check(lb["stages"]["screen"] == 4 and lb["facets"]["todo"] == 1 and len(sc) == 3 and all(x["summary"] for x in lb["items"] if x["status"] == "done"), "简历库按职位计数、带摘要")
    check(cl.get(f"/api/library?job={java}&stage=screen&f=todo").json()["total"] == 1, "简历库筛选：无法读取")
    from app.redact import redact as _rd
    check("华为" in _rd("张三\n就职于华为技术有限公司", "张三-华为.pdf")[0], "文件名里的公司名不会被当成姓名隐去")
    ph = _rd("手机:138 1234 5678\nx | 138-123-45678\n+86 1381 2345 678\n2019.03-2021.06", "")[0]
    import re
    check(not re.search(r"\d{3}[ -]\d{3,4}[ -]\d{3,5}", ph) and "2019.03-2021.06" in ph, "空格、短横分隔的手机号也隐去，日期不误伤")
    split = "个人简历\n亮\n出生年月:2006-07\n李杰\n性 别:男\n电 话:15721595998"
    check(info.extract(split, "244110124李杰亮简历.pdf").get("name") == "李杰亮" and "亮\n" not in _rd(split, "244110124李杰亮简历.pdf")[0],
          "PDF 把名字拆成两行时取全名，两半都隐去")
    check(info.extract("工作经历\n2019.03-至今 上海华宝洋葱商业管理有限公司 舆情顾问\n定期对公司需要的舆情信息进行采集", "").get("company") == "上海华宝洋葱商业管理有限公司",
          "「定期对公司」不当公司名")

    print("阶段：淘汰 / 恢复")
    check(cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "rejected"}).status_code == 400, "淘汰不写原因 → 400")
    cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "rejected", "reason": "经验不足"})
    d = cl.get(f"/api/jobs/{java}/results").json()
    check(d["stages"]["rejected"] == 1 and d["stages"]["screen"] == 3, f"阶段计数：{d['stages']}")
    cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "screen"})
    check(cl.get(f"/api/jobs/{java}/results").json()["stages"]["rejected"] == 0, "恢复到初筛")

    print("推进到下一步")
    r = cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "interview"})
    check(r.status_code == 200 and cl.get(f"/api/jobs/{java}/results").json()["stages"]["interview"] == 1, "初筛 → 面试库")
    L = cl.get("/api/library", params={"stage": "interview"}).json()
    check([x["id"] for x in L["items"]] == [done[2]["id"]], "人才库「已入选」能看到")
    check(cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "offer"}).status_code == 400, "旧阶段不再接受")
    cl.post("/api/stage", json={"ids": [done[2]["id"]], "stage": "screen"})

    print("推荐给用人部门")
    s = cl.post(f"/api/jobs/{java}/share", json={"ids": [done[0]["id"], done[1]["id"]], "note": "这两位请看下"}).json()
    tok = s["token"]
    check(len(tok) >= 16, "生成不可猜的链接")
    v = cl.get(f"/api/share/{tok}").json()
    check(len(v["resumes"]) == 2 and "review" not in v["resumes"][0] and v["note"] == "这两位请看下",
          "用人部门只看到这 2 份，看不到 HR 复核")
    check(v["resumes"][0]["info"].get("name") and not {"phone", "email", "age", "gender"} & set(v["resumes"][0]["info"]), "用人部门看到姓名和经历，看不到联系方式")
    check(not v["full"] and v["resumes"][0]["pages"] == [] and "text" in v["resumes"][0] and cl.get(f"/api/share/{tok}/{done[0]['id']}/page/1.png").status_code == 404, "默认不带原件")
    s2 = cl.post(f"/api/jobs/{java}/share", json={"ids": [done[0]["id"]], "full": True}).json()["token"]
    check(cl.get(f"/api/share/{s2}/{done[0]['id']}/page/1.png").status_code == 200, "HR 勾选后对方可看原简历")
    check(cl.get(f"/api/share/{s2}/{done[1]['id']}/page/1.png").status_code == 404, "看不到没推荐的人的原件")
    check(cl.get("/r/" + tok).status_code == 200, "免登录页面可打开")
    check(cl.post(f"/api/share/{tok}/feedback", json={"resume_id": done[2]["id"], "verdict": "pass"}).status_code == 404,
          "不能反馈本次没推荐的简历")
    check(cl.post(f"/api/share/{tok}/feedback", json={"resume_id": done[1]["id"], "verdict": "reject"}).status_code == 400,
          "选「不合适」必须写原因")
    cl.post(f"/api/share/{tok}/feedback", json={"resume_id": done[0]["id"], "verdict": "pass"})
    cl.post(f"/api/share/{tok}/feedback", json={"resume_id": done[1]["id"], "verdict": "reject", "note": "缺少高并发经验"})
    t = cl.get("/api/todo").json()["todo"]
    check(t["hm_back"] == 2 and t["hm_wait"] == 0, "首页：用人部门已反馈 2 份待处理")
    n = cl.get("/api/notices").json()
    check(n["unread"] >= 3 and "缺少高并发经验" in n["items"][0]["text"], f"反馈生成通知：{n['items'][0]['text']}")
    cl.post("/api/notices/read")
    check(cl.get("/api/notices").json()["unread"] == 0, "全部标为已读")
    with db.conn() as c:
        c.execute("UPDATE shares SET created=created-15*86400")
    check(cl.get(f"/api/share/{tok}").status_code == 404, "链接 14 天后过期")

    print("搜索 / 设置")
    sr = cl.get("/api/search", params={"q": "出纳"}).json()
    check(sr["jobs"] and sr["jobs"][0]["title"] == "出纳", "按岗位名搜索")
    check(cl.get("/api/search", params={"q": "张三"}).json()["resumes"], "按文件名搜候选人")
    st = cl.put("/api/settings", json={"interval_min": 1, "company": "  示例科技  "}).json()
    check(st["interval_min"] == 5 and st["company"] == "示例科技", "收件间隔最少 5 分钟；公司名去空格")

    print("手动创建职位")
    mk = lambda **k: cl.post("/api/jobs/manual", json=k)
    check(mk(title=" ").status_code == 400 and mk(title="会计").status_code == 400, "职位名称、技能要求必填")
    j = mk(title="总账会计", edu="本科", years=3, skills=["总账核算", "纳税申报", "总账核算", "金蝶"], bonus=["中级职称"], city="上海",
           salary_min=20, salary_max=12, headcount=2, family="func").json()
    cs = j["profile"]["criteria"]
    check([c["type"] for c in cs] == ["must", "must", "core", "core", "core", "bonus"] and len({c["id"] for c in cs}) == 6, f"表单 → {len(cs)} 条筛选条件，重复的去掉")
    check(j["meta"]["salary_min"] == 12 and j["meta"]["headcount"] == 2 and j["profile"]["family"] == "func", "薪资上下限填反自动换过来")
    with db.conn() as c:
        check(not c.execute("SELECT 1 FROM ledger WHERE job_id=?", (j["id"],)).fetchone(), "手动建岗不扣点")
    r = cl.post(f"/api/jobs/{j['id']}/resumes", files=[("files", ("王会计.docx", DOCX, "application/octet-stream"))])
    d = wait(cl, j["id"])
    check(d["counts"]["done"] == 1, "手动建的职位能直接初筛")
    j2 = cl.put(f"/api/jobs/{j['id']}/info", json={"title": "高级总账会计", "city": "杭州"}).json()
    check(j2["title"] == "高级总账会计" and j2["version"] == j["version"], "改基本信息不影响筛选标准版本")
    cl.put(f"/api/jobs/{j['id']}/status", json={"status": "closed"})
    MAILS.append(mail("【高级总账会计】吴十", [("吴十.pdf", PDF3 + b"\n%10", "pdf")]))
    check(cl.post("/api/mail/sync").json()["inbox"] == 1, "关闭的职位不再自动收简历")

    print("报表 / 简历库 / 导出")
    rp = cl.get("/api/report").json()
    check(rp["total"]["n"] == sum(x["n"] for x in rp["jobs"]) == sum(x["n"] for x in rp["channels"]) and len(rp["days"]) == 14, f"报表口径一致：{rp['total']}")
    check(cl.get("/api/library", params={"channel": "boss"}).json()["total"] and cl.get("/api/library", params={"q": "张三"}).json()["total"] == 1, "按渠道、姓名查简历库")
    from openpyxl import load_workbook
    import io
    ws = load_workbook(io.BytesIO(cl.get(f"/api/jobs/{java}/export.xlsx").content)).worksheets[0]
    check([c.value for c in ws[1]][2:5] == ["姓名", "电话", "邮箱"] and "张三" in [r[2].value for r in ws.iter_rows(min_row=2)], "导出含姓名和联系方式")
    check(cl.get("/api/learning").status_code == 200 and cl.get("/api/overview").status_code == 200, "学习库、概览可用")

    print("局域网访问")
    main.ACCESS_CODE = "abc123"
    check(cl.get("/api/jobs").status_code == 401 and cl.get("/r/x").status_code == 200, "其他设备没有访问码 → 401；推荐页不受影响")
    check(cl.get("/?code=abc123", follow_redirects=False).status_code == 307 and cl.get("/api/jobs").status_code == 200, "带访问码打开一次后可用")
    main.ACCESS_CODE = ""

    print("删除")
    one = wait(cl, j["id"])["resumes"][0]["id"]
    cl.delete(f"/api/jobs/{j['id']}")
    check(not files.orig(one), "删职位时原件一起删")
    cl.delete("/api/all")
    check(not os.path.isdir(files.root()) or not os.listdir(files.root()), "全部清空：原件一并删除")
    check(cl.get("/api/mailboxes").json() == [] and cl.get("/api/notices").json()["items"] == [],
          "全部清空：邮箱授权码、通知、推荐链接一并删除")

os.remove(os.environ["JIANPIN_DB"])
print("\n全部通过" if ok else "\n有失败项"); sys.exit(0 if ok else 1)
