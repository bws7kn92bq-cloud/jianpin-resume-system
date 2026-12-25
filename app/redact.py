"""送模型前脱敏：隐去姓名、联系方式、证件号、性别、年龄/出生日期、民族、婚育、籍贯、政治面貌、照片说明。
模型只看到脱敏后的文本；引用核验和原文高亮也在脱敏文本上进行。"""
from __future__ import annotations

import re

LABELS = {
    "性别": "[性别已隐去]", "民族": "[民族已隐去]", "婚姻状况": "[婚育已隐去]", "婚姻": "[婚育已隐去]",
    "婚育": "[婚育已隐去]", "籍贯": "[籍贯已隐去]", "户籍": "[籍贯已隐去]", "户口": "[籍贯已隐去]",
    "政治面貌": "[政治面貌已隐去]", "出生日期": "[出生日期已隐去]", "出生年月": "[出生日期已隐去]",
    "生日": "[出生日期已隐去]", "年龄": "[年龄已隐去]", "身高": "[身体信息已隐去]", "体重": "[身体信息已隐去]",
    "健康状况": "[健康信息已隐去]", "宗教": "[宗教信息已隐去]",
}

PATTERNS = [
    # 手机号：任意位置用空格 / 短横分隔都认（138 1234 5678、1381-234-5678、+86 138-123-45678）
    (re.compile(r"(?<![\d+])(?:\+?86[ \t\-－—]?)?1[3-9](?:[ \t\-－—]?\d){9}(?!\d)"), "[电话已隐去]"),
    (re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)"), "[电话已隐去]"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[邮箱已隐去]"),
    (re.compile(r"(?<![\dA-Za-z])\d{17}[\dXx](?![\dA-Za-z])"), "[证件号已隐去]"),
    (re.compile(r"(微信|WeChat|QQ)\s*[:：]?\s*[\w-]{5,}", re.I), r"\1：[已隐去]"),
    (re.compile(r"(?<![\d.])\d{2}\s*周?岁"), "[年龄已隐去]"),
    (re.compile(r"(?<![\u4e00-\u9fa5])(男|女)(?=\s*[|｜/／,，·]|\s*$)", re.M), "[性别已隐去]"),
    (re.compile(r"(已婚|未婚|已育|未育|离异)(已育|未育)?"), "[婚育已隐去]"),
    (re.compile(r"(中共党员|共青团员|群众|预备党员)"), "[政治面貌已隐去]"),
    (re.compile(r"(汉族|回族|满族|壮族|藏族|维吾尔族|蒙古族|苗族|彝族|土家族)"), "[民族已隐去]"),
    (re.compile(r"\[?(照片|头像|证件照)\]?"), "[照片已隐去]"),
]

NAME_RE = re.compile(r"姓\s*名\s*[:：]\s*([\u4e00-\u9fa5·]{2,5})")
CJK_LINE = re.compile(r"^[\u4e00-\u9fa5·]{2,4}$")
SURNAMES = set("王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾肖田董袁潘于蒋蔡余杜叶程苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤欧"
               "傅宁康翁柯章俞虞季郁郇华卜施柳鲍费岑滕殷毕安常乐时皮卞齐伍元平穆萧祁邢裴管聂庄车甘厉葛邬冉景鞠束仲郎蔺童游詹阎詹米温柴瞿阮蓝闵麻強强路娄危颜梅盛刁骆应霍虞凌辛简饶沙申桑桂濮牛寿边燕冀郏浦尚农别晏充慕连茹艾鱼容古易慎戈终衡步都耿满弘匡国文寇广禄东利蔚越隆师巩厍晁勾敖融訾那空毋沙乜养须丰关蒯相查后荆红游竺权逯盖益桓公丘左樊司楚佟仇倪项窦奚花裘骆卓阚屠芮戚甄祝嵇纪舒褚楼庞岳翟谷樊雍栾解宫苗臧计伏成缪宗包储晋涂惠原代井冷商尤曲操藕谌贡辜铁管")
COMPOUND = ("欧阳", "上官", "司马", "诸葛", "夏侯", "皇甫", "尉迟", "公孙", "慕容", "令狐", "司徒", "端木", "东方", "长孙", "宇文")
NOT_NAME = {"生日", "应届生", "女士", "先生", "张女士", "王女士", "个人简历", "简历", "求职意向", "基本信息", "个人信息", "教育背景", "工作经历", "项目经历", "自我评价", "专业技能", "应聘职位",
            "应届", "实习生", "高级", "资深", "平面设计", "市场营销", "人事行政", "中英文", "金融", "华东", "安全", "成本", "时间", "关于", "文员",
            "相关", "国际", "应用", "计算机", "管理", "东方", "经验", "武汉", "江西", "广东", "广州", "江苏", "安徽", "山东", "河南", "常州", "宁波",
            "安庆", "常熟", "成都", "景德镇", "温州", "金华", "柳州", "易瑞", "方向", "包装", "计划", "文档", "管培生", "高管", "安卓", "游戏", "原画",
            "利润", "广告", "国内", "公司", "连锁", "应聘", "文案", "车间", "质量", "物流", "司机", "会计", "东莞", "关键", "师范", "程序员", "解决方案",
            "马来西亚", "左右", "宗旨", "古筝", "康复", "向上", "相册", "万科", "方案", "时尚", "陕西", "别人", "广西", "强", "宁夏", "贵州", "江西樟树",
            "商务", "商业", "商品", "商场", "商家", "商标", "商城", "代理", "代表", "代码", "管培", "管道", "管控", "操作", "操盘", "铁路", "铁岭", "曲阜", "曲线",
            "冷链", "冷库", "贡献", "尤其", "井冈山", "华为", "金蝶", "万达", "安踏", "东软", "方正"}
_NAME_STOP = re.compile("简历|求职|应聘|个人|职位|岗位|工程师|经理|专员|主管|总监|设计|会计|运营|销售|助理|行政|人事|市场|财务|实习|翻译|物流|质量|法学|硕士|"
                        "本科|博士|大学|学院|公司|经验|工作|年|推荐|副本|中英文|前端|后端|开发|产品|策划|客服|采购|编辑|投递|最新|菁客|营销|师$|员$|女士$|先生$")
_LABELLED_VALUE = re.compile(r"(籍\s*贯|户\s*籍|户\s*口|城\s*市|住\s*址|现\s*居|居住地|所在地|民\s*族|意向|专\s*业|学\s*校|地\s*址)\S{0,4}\s*[:：]")


def _is_name(tok: str) -> bool:
    return bool(CJK_LINE.match(tok)) and tok not in NOT_NAME and (tok[0] in SURNAMES or tok[:2] in COMPOUND) and not _NAME_STOP.search(tok) \
        and (len(tok) <= 3 or tok[:2] in COMPOUND or tok[1] in SURNAMES or "·" in tok)


def name_from_filename(fn: str) -> list[str]:
    """文件名里像人名的词，如「王文锦 简历.docx」「01_陈思琪_前端.pdf」→ ['王文锦']。"""
    base = re.sub(r"\.[A-Za-z0-9]+$", "", fn or "")
    base = re.sub(r"(的)?(个人)?(求职)?简历", " ", base)
    base = re.sub(r"(?<=[\u4e00-\u9fa5]) (?=[\u4e00-\u9fa5](?:[^\u4e00-\u9fa5]|$))", "", base)  # 「赵 莹」
    return [t for t in re.split(r"[^\u4e00-\u9fa5]+", base) if _is_name(t)]


def find_name(text: str, filename: str = "") -> str | None:
    got = _find_name(text, filename)
    if got:  # PDF 把「李杰亮」拆成「李杰」「亮」两行时，正文只找到前半截；文件名里的全名更完整
        for t in name_from_filename(filename):
            if len(t) > len(got) and t.startswith(got) and re.search(rf"^\s*{re.escape(t[len(got):])}\s*$", text, re.M):
                return t
    return got


def _find_name(text: str, filename: str = "") -> str | None:
    m = NAME_RE.search(text)
    if m and m.group(1) not in NOT_NAME and not _NAME_STOP.search(m.group(1)):
        return m.group(1)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    flat = re.sub(r"\s+", "", "".join(lines))
    cands = name_from_filename(filename)
    for t in cands:              # 文件名里的名字在正文也出现：最可靠
        if t in flat:
            return t
    for line in lines[:4]:  # 「王五的简历」「王五个人简历」（招聘网站转发的邮件正文常见）
        m = re.match(r"([\u4e00-\u9fa5·]{2,4}?)(?:的)?(?:个人)?简历", line)
        if m and _is_name(m.group(1)):
            return m.group(1)
    for line in lines[:4]:
        if _LABELLED_VALUE.search(line):
            continue
        tight = re.sub(r"\s+", "", line)  # 「曾 婷」
        for tok in (re.split(r"[\s|｜]", line)[0], tight if len(tight) <= 4 else ""):
            if tok and _is_name(tok):
                return tok
    # 双栏、表格简历：前 40 行里紧邻性别/年龄/电话的独立人名；带「籍贯：」「城市：」等标签的行不算
    for i, line in enumerate(lines[:40]):
        near = " ".join(lines[max(0, i - 1):i + 3])
        if _LABELLED_VALUE.search(line) or not re.search(r"岁|性别|电话|手机|邮箱|男|女|@|(?<!\d)1[3-9]\d{9}(?!\d)", near):
            continue
        for tok in re.split(r"[\s|｜,，:：()（）]+", line):
            if _is_name(tok):
                return tok
    return cands[0] if cands else None


def redact(text: str, filename: str = "") -> tuple[str, list[str]]:
    hidden: list[str] = []
    name = find_name(text, filename)
    if name:
        text = re.sub(r"[ \t]*".join(map(re.escape, name)), "[姓名已隐去]", text)  # 「曾 婷」中间有空格也隐去
        for k in range(1, len(name)):  # 名字被拆成两行（「李杰」/「亮」）：只隐去恰好是半截名字的独立行
            if re.search(rf"^[ \t]*{re.escape(name[:k])}[ \t]*$", text, re.M) and re.search(rf"^[ \t]*{re.escape(name[k:])}[ \t]*$", text, re.M):
                text = re.sub(rf"^[ \t]*(?:{re.escape(name[:k])}|{re.escape(name[k:])})[ \t]*$", "[姓名已隐去]", text, flags=re.M)
        if len(name) >= 2:  # 「张先生」「张女士」
            text = re.sub(re.escape(name[0]) + r"(先生|女士|同学)", "[姓名已隐去]", text)
        hidden.append("姓名")
    for t in name_from_filename(filename):  # 同姓、写法不一致（张扬 / 张杨）时两个都隐去；不同姓的多半是公司名，不动
        if name and t != name and t[0] == name[0] and t in text:
            text = text.replace(t, "[姓名已隐去]")
            hidden.append("姓名")
    for label, rep in LABELS.items():
        pat = re.compile(label + r"\s*[:：]\s*[^\s|｜,，;；]{1,20}")
        if pat.search(text):
            text = pat.sub(label + "：" + rep, text)
            hidden.append(label)
    for pat, rep in PATTERNS:
        if pat.search(text):
            text = pat.sub(rep, text)
            hidden.append(rep.strip("[]").replace("已隐去", "") or "联系方式")
    return text, sorted(set(hidden))
