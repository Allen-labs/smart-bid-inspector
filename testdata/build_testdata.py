"""构造带标准答案的演示数据集（MD-01 至 MD-10）。

素材全部来自真实文件：真实招标文件里的中性条款、真实投标技术标的正文。
在真实素材上植入已知问题，答案写进 answers.yaml，审查结果可以逐条对照。

主样例是五家投标人：甲乙丙三家沿用原有埋点（答案 M01 至 M12 不变），
丁是文件混装，戊与乙是关联企业；丙是干净投标人，作对照。
招标文件里另有两处要求矛盾与两处不应报出的政策扶持条款，只作对照，不进答案。

本脚本不导入后端模块：后端各组正在并行改造，演示数据要能独立重建。
规则匹配直接读同一份领域包（packs/lighting-maintenance/rules/pre_tender.yaml），
语义与 app.inspection.rules.match 一致；样本与引擎的对照由 backend/tests 里的单测负责。

用法：python testdata/build_testdata.py [原始材料目录]
"""

from __future__ import annotations

import re
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

import yaml
from docx import Document as Docx
from docx.shared import Inches, Pt

HERE = Path(__file__).resolve().parent
SAMPLES = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent.parent
OUT = HERE / "files"
RULE_PACK = HERE.parent / "packs" / "lighting-maintenance" / "rules" / "pre_tender.yaml"
MAX_BYTES = 2 * 1024 * 1024  # 单个演示文件不超过 2 MB

# ---------- 投标人（测试用的虚构名称，不使用真实企业名称） ----------
BIDDER_A = "上海甲辰照明工程有限公司"
BIDDER_B = "上海乙巳电气安装有限公司"
BIDDER_C = "上海丙戌照明科技有限公司"
BIDDER_D = "上海丁亥市政养护有限公司"
BIDDER_E = "上海戊子照明设备有限公司"
# 统一社会信用代码：虚构值，只用来演示平台表与外部快照的字段
CREDIT_CODES = {
    BIDDER_A: "91310115MA1K3A01X1",
    BIDDER_B: "91310115MA1K3B02X2",
    BIDDER_C: "91310115MA1K3C03X3",
    BIDDER_D: "91310115MA1K3D04X4",
    BIDDER_E: "91310115MA1K3E05X5",
}

# ---------- 标前：植入的问题条款（规则编号即答案） ----------
PLANTED: list[tuple[str, str, str]] = [
    ("A1-01", "第二章 投标人须知", "投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构，投标时提供营业执照或分支机构登记证明。"),
    ("A1-02", "第二章 投标人须知", "外地企业须在投标前完成进沪备案手续，并提供备案证明。"),
    ("A1-03", "第二章 投标人须知", "投标人的上海市建设工程企业信用评价分不低于 80 分。"),
    ("A1-04", "第二章 投标人须知", "投标人近三年具有浦东新区行政区域内的路灯养护项目业绩不少于 2 个，提供合同及验收证明。"),
    ("A3-01", "第三章 资格条件", "投标人注册资本不少于 5000 万元人民币。"),
    ("A3-03", "第三章 资格条件", "投标人成立满 8 年，以营业执照登记日期为准。"),
    ("A3-05", "第三章 资格条件", "项目组人员不少于 25 人，且全部在本单位缴纳社保，投标时提供社保证明。"),
    ("A3-08", "第三章 资格条件", "投标保证金仅接受投标人基本户开户行出具的银行保函。"),
    ("A4-01", "第三章 资格条件", "投标人须为国有控股企业。"),
    ("A4-02", "第三章 资格条件", "本项目不接受联合体投标。"),
    ("A5-01", "第四章 技术要求", "投标人所投灯具须采用 PHILIPS 品牌 BVP281 系列或同档次产品。"),
    ("A5-03", "第四章 技术要求", "投标人须提供灯具制造商针对本项目的唯一授权书及原厂售后承诺。"),
    ("A6-01", "第五章 评标办法", "投标人具有 ISO9001、ISO14001、ISO45001 三体系认证证书的，每项得 2 分，最高 6 分。"),
    ("A6-04", "第五章 评标办法", "综合实力评审满分 20 分，由评委根据投标人的整体情况酌情评分。"),
    ("A6-05", "第五章 评标办法", "本项目采用综合评分法，满分 100 分，其中价格分 8 分。"),
    ("A7-01", "第四章 技术要求", "投标人须同时具备不少于 2000 平方米的自有仓库、5 辆工程车及不少于 3 个类似业绩。"),
    ("A7-04", "第二章 投标人须知", "投标文件须递交原件并现场验证。"),
    ("A7-07", "第四章 技术要求", "本项目质保期 8 年，接到报修通知后 1 小时内到场。"),
]

# ---------- 标前：不应被报出的中性条款（真实文件里常见的要求） ----------
NEUTRAL: list[str] = [
    "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
    "投标人须具有良好的商业信誉和健全的财务会计制度。",
    "投标人须具有履行合同所必需的设备和专业技术能力。",
    "投标人须有依法缴纳税收和社会保障资金的良好记录。",
    "参加本次采购活动前三年内，在经营活动中没有重大违法记录。",
    "投标文件须由法定代表人或其授权代表签署，并加盖公章。",
    "投标文件正本 1 份，副本 4 份，密封后递交。",
    "投标截止时间：2026 年 1 月 15 日 9 时 30 分。",
    "本项目最高限价为 986.5 万元，投标报价超过最高限价的作否决投标处理。",
    "投标有效期为 90 天，自投标截止之日起算。",
    "中标人须在收到中标通知书后 30 日内与招标人签订合同。",
    "中标后，项目负责人须常驻现场并保证每月不少于 20 天在岗。",
    "中标人应在项目所在地设立售后服务点，接到报修后 4 小时内到场。",
    "投标人须提供近三年经审计的财务报告。",
    "投标文件应包括投标函、法定代表人身份证明、授权委托书、投标报价表、技术方案、偏离表。",
    "技术方案应包括施工组织设计、质量保证措施、安全文明施工措施、应急预案。",
    "灯具须符合 GB 7000.1 及 CJJ 45 相关标准。",
    "投标人所投产品须提供国家强制性产品认证（CCC）证书。",
    "投标人须承诺不将本项目转包或违法分包。",
    "评标办法：技术部分 40 分、商务部分 20 分、价格部分 30 分、信誉部分 10 分。",
    "投标人须提供项目负责人近 6 个月的社保证明。",
    "评标委员会由 5 名成员组成，其中技术、经济等方面的专家不少于成员总数的三分之二。",
]

# ---------- 标前：要求矛盾（招标要求清单的冲突检测用，不进答案表的问题条款） ----------
# 矛盾一：评分分值合计 110 分，与“满分 100 分”对不上；
# 矛盾二：质保期在第四章写 8 年、第六章写 3 年、第八章写 2 年，同一事项三处数值不一致。
CONTRADICTIONS: list[tuple[str, str]] = [
    ("第五章 评标办法", "本项目评分标准为：技术部分 45 分、商务部分 25 分、价格部分 20 分、信誉部分 20 分，合计 110 分。"),
    ("第六章 合同条款", "本项目质保期为 3 年，自竣工验收合格之日起算，质保期内免费更换故障灯具。"),
    ("第八章 投标文件格式", "投标人应在投标函中承诺质保期不少于 2 年，并在偏离表中逐条说明。"),
]

# ---------- 标前：政策扶持条款（只作对照，任何情况下都不应报出） ----------
POLICY: list[tuple[str, str]] = [
    ("第七章 政策扶持条款", "本项目专门面向中小企业采购，供应商须符合《政府采购促进中小企业发展管理办法》规定的小微企业标准。"),
    ("第七章 政策扶持条款", "对小型和微型企业（含监狱企业、残疾人福利性单位）投标人的投标报价给予 6% 的价格扣除；本项目落实支持脱贫地区产品政策，同等条件下优先采购脱贫地区产品。"),
]

# ---------- 标中：丙的授权委托书扫描件（丙与丁的文件里是同一张图） ----------
LETTER_LINES = [
    "授权委托书",
    "委托人：上海丙戌照明科技有限公司",
    "受托人：李某",
    "委托事项：办理 2026 年浦东新区路灯电费",
    "及运维费专项大修工程的投标事宜。",
    "委托期限：自签署之日起至投标有效期届满。",
    "（演示数据，非真实文件）",
]

PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IDNUM = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
BANK = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
NAME_LABEL = re.compile(
    r"(项目负责人|项目经理|联系人|授权代表|法定代表人|技术负责人|安全负责人|姓名)\s*[:：]\s*[\u4e00-\u9fa5]{2,4}"
)
COMPANY = re.compile(r"[\u4e00-\u9fa5（）()]{2,24}(?:有限公司|股份有限公司|有限责任公司)")
FAKE_NAMES = ["张某", "李某", "王某", "赵某", "陈某", "刘某"]

# 与引擎一致的条款切分与过滤规则（app.inspection.units）
SENTENCE_SPLIT = re.compile(r"(?<=[。；;])")
TOC_RE = re.compile(r"(\.{4,}|…{2,}|\s{6,}\d+\s*$)")
PAGE_NO_RE = re.compile(r"^\s*(第\s*\d+\s*页|\d+\s*/\s*\d+|-?\s*\d+\s*-?)\s*$")
HAS_WORD_RE = re.compile(r"[\u4e00-\u9fa5A-Za-z]")


def mask(text: str, index: int) -> str:
    """把真实文件里的个人信息换成虚构值，测试数据里不留真实的人。"""
    text = PHONE.sub("13800138000", text)
    text = EMAIL.sub("lianxi@jiachen.example", text)
    text = IDNUM.sub("310101199001011234", text)
    text = BANK.sub("6222020000000000000", text)
    return NAME_LABEL.sub(lambda m: f"{m.group(1)}：{FAKE_NAMES[index % len(FAKE_NAMES)]}", text)


# ---------- 规则匹配（与 app.inspection.rules 同一份规则包、同一套语义） ----------


def load_rules() -> list[dict]:
    data = yaml.safe_load(RULE_PACK.read_text(encoding="utf-8")) or {}
    rules = []
    for item in data.get("rules", []):
        numeric = item.get("numeric") or {}
        rules.append(
            {
                "id": item["id"],
                "patterns": [re.compile(p) for p in item["patterns"]],
                "exclude": tuple(item.get("exclude", [])),
                "numeric_group": numeric.get("group"),
                "numeric_max": numeric.get("max"),
            }
        )
    return rules


def match(text: str, rules: list[dict]) -> list[str]:
    """一条条款命中了哪些规则编号。语义与引擎一致：排除词优先，数值超上限不报。"""
    hits: list[str] = []
    for rule in rules:
        if any(word in text for word in rule["exclude"]):
            continue
        for pattern in rule["patterns"]:
            found = pattern.search(text)
            if not found:
                continue
            if rule["numeric_group"] is not None:
                try:
                    value = int(found.group(rule["numeric_group"]))
                except (TypeError, ValueError):
                    continue
                if value > (rule["numeric_max"] or 0):
                    continue
            hits.append(rule["id"])
            break
    return hits


def split_sentences(text: str, min_length: int = 12) -> list[str]:
    """把一段文字切成条款单元：目录行、页码、纯符号行不要。"""
    pieces = []
    for piece in SENTENCE_SPLIT.split(text):
        item = piece.strip()
        if len(item) < min_length or not HAS_WORD_RE.search(item):
            continue
        if TOC_RE.search(item) or PAGE_NO_RE.match(item):
            continue
        pieces.append(item)
    return pieces


def write_docx(
    path: Path, title: str, sections: list[tuple[str, list[str]]], picture: Path | None = None
) -> None:
    doc = Docx()
    doc.styles["Normal"].font.name = "微软雅黑"
    doc.styles["Normal"].font.size = Pt(10.5)
    doc.add_heading(title, level=0)
    for heading, paragraphs in sections:
        doc.add_heading(heading, level=1)
        for paragraph in paragraphs:
            doc.add_paragraph(paragraph)
    if picture is not None:
        # 图片段落没有文字：解析层会跳过它，但图片本身会被取出来算指纹
        doc.add_picture(str(picture), width=Inches(3.2))
    doc.save(str(path))


def patch_docx(path: Path, *, author: str, last_modified_by: str, company: str, created: str, modified: str, rsids: list[str]) -> None:
    """改写 Word 的文档属性与编辑会话标识：标中“同人编制”靠这些信号。"""
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "docProps/core.xml":
                xml = data.decode("utf-8")
                for tag, value in (
                    ("dc:creator", author),
                    ("cp:lastModifiedBy", last_modified_by),
                ):
                    xml = re.sub(rf"<{tag}>.*?</{tag}>", f"<{tag}>{value}</{tag}>", xml, flags=re.S)
                for tag, value in (("dcterms:created", created), ("dcterms:modified", modified)):
                    xml = re.sub(rf"(<{tag}[^>]*>).*?(</{tag}>)", rf"\g<1>{value}\g<2>", xml, flags=re.S)
                data = xml.encode("utf-8")
            elif item.filename == "docProps/app.xml":
                xml = data.decode("utf-8")
                if "<Company>" in xml:
                    xml = re.sub(r"<Company>.*?</Company>", f"<Company>{company}</Company>", xml, flags=re.S)
                else:
                    xml = xml.replace("</Properties>", f"<Company>{company}</Company></Properties>")
                data = xml.encode("utf-8")
            elif item.filename == "word/settings.xml":
                xml = data.decode("utf-8")
                block = "<w:rsids>" + "".join(f'<w:rsid w:val="{r}"/>' for r in rsids) + "</w:rsids>"
                xml = xml.replace("</w:settings>", block + "</w:settings>")
                data = xml.encode("utf-8")
            dst.writestr(item, data)
    shutil.move(str(tmp), str(path))


def letter_image(path: Path) -> None:
    """生成一张“授权委托书”扫描件图片。

    丙的文件里本来就有这份授权书，丁的文件里混进了同一张图：
    两家文件出现内容相同的图片，是文件异常一致的一类线索。
    """
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=420, height=560)
    y = 70
    for line in LETTER_LINES:
        page.insert_text((48, y), line, fontname="china-ss", fontsize=14)
        y += 34
    pixmap = page.get_pixmap(dpi=150)
    doc.close()
    pixmap.save(str(path))


def media_blobs(path: Path) -> list[bytes]:
    """Word 里嵌的图片原始字节，按文件名排序。"""
    with zipfile.ZipFile(path) as archive:
        return [archive.read(name) for name in sorted(archive.namelist()) if name.startswith("word/media/")]


def real_neutral_clauses(rules: list[dict]) -> list[str]:
    """从真实招标文件里挑出规则不命中的条款，作为“未发现异常”的对照。"""
    import pymupdf

    pdf = SAMPLES / "招标文件" / "招标文件-2025年浦东新区路灯电费及运维费专项大修工程.pdf"
    picked: list[str] = []
    seen: set[str] = set()
    with pymupdf.open(str(pdf)) as doc:
        for page in doc:
            for block in page.get_text("blocks"):
                if block[6] != 0:
                    continue
                for text in split_sentences(block[4] or ""):
                    if not 22 <= len(text) <= 120 or text in seen or "……" in text:
                        continue
                    if not any(word in text for word in ("投标", "评标", "合同", "招标", "中标")):
                        continue
                    if match(text, rules):
                        continue
                    seen.add(text)
                    picked.append(text)
                    if len(picked) >= 24:
                        return picked
    return picked


def build_tender(rules: list[dict]) -> None:
    sections: dict[str, list[str]] = {}
    for _rule, heading, text in PLANTED:
        sections.setdefault(heading, []).append(text)
    for heading, text in [*CONTRADICTIONS, *POLICY]:
        sections.setdefault(heading, []).append(text)
    neutral = NEUTRAL + real_neutral_clauses(rules)
    for text in neutral:
        sections.setdefault("第六章 其他条款（真实文件摘录与常规要求）", []).append(text)
    # 打散：让问题条款和普通条款混在一起，更接近真实文件
    body = sections.pop("第六章 其他条款（真实文件摘录与常规要求）")
    ordered: list[tuple[str, list[str]]] = []
    for heading, items in sections.items():
        merged = items + body[len(ordered) * 4 : len(ordered) * 4 + 4]
        ordered.append((heading, merged))
    ordered.append(("第六章 其他条款", body[len(ordered) * 4 :]))
    write_docx(OUT / "tender_test.docx", "招标文件（测试样本）", ordered)
    print(
        f"招标文件：植入 {len(PLANTED)} 条问题条款，{len(CONTRADICTIONS)} 条矛盾条款，"
        f"{len(POLICY)} 条政策扶持条款，{len(neutral)} 条对照条款"
    )


def build_bids() -> None:
    import pymupdf

    real = SAMPLES / "普陀电脑技术标书（圆方）.docx"
    units = [text for paragraph in Docx(str(real)).paragraphs for text in split_sentences(paragraph.text, min_length=6)]
    text_all = "\n".join(units)
    names = Counter(COMPANY.findall(text_all))
    original = names.most_common(1)[0][0] if names else "某公司"

    base: list[str] = []
    for index, text in enumerate(units):
        text = mask(text, index)
        text = text.replace(original, BIDDER_A)
        base.append(text)
    base = [t for t in base if len(t) >= 8][:260]

    contact_a = "联系人：张某；联系电话：13800138000；电子邮箱：lianxi@jiachen.example"
    paragraphs_a = [*base, contact_a]
    write_docx(OUT / "bid_A.docx", f"{BIDDER_A} 技术标（测试样本）", [("技术标正文", paragraphs_a)])
    patch_docx(
        OUT / "bid_A.docx",
        author="张工",
        last_modified_by="张工",
        company=BIDDER_A,
        created="2026-01-10T09:12:00Z",
        modified="2026-01-10T09:40:00Z",
        rsids=[f"00A1B2{i:02X}" for i in range(12)],
    )

    # 乙：甲的底稿改一改：公司名换成自己的，四分之一的段落改几个字，留一处甲的名称（混装），联系方式照抄
    paragraphs_b: list[str] = []
    for index, text in enumerate(paragraphs_a):
        text = text.replace(BIDDER_A, BIDDER_B)
        if index % 4 == 1 and len(text) > 30:
            text = text.replace("应", "应当", 1).replace("须", "必须", 1) + "（已核对）"
        paragraphs_b.append(text)
    paragraphs_b.append(f"授权委托书：受托人 李某，原编制单位：{BIDDER_A}。")
    write_docx(OUT / "bid_B.docx", f"{BIDDER_B} 技术标（测试样本）", [("技术标正文", paragraphs_b)])
    patch_docx(
        OUT / "bid_B.docx",
        author="张工",
        last_modified_by="张工",
        company=BIDDER_A,  # 与甲相同、且不是乙自己的名称
        created="2026-01-10T09:16:30Z",
        modified="2026-01-10T09:44:00Z",
        rsids=[f"00A1B2{i:02X}" for i in range(12)],
    )

    # 丙：独立编写，文字、属性、联系方式都不同；附件里有自己的授权委托书扫描件
    image = OUT / "_letter.png"
    letter_image(image)
    paragraphs_c = [
        f"投标文件编制说明：本技术标由{BIDDER_C}独立编制。",
        "工程概况：本项目为路灯电费及运维费专项大修，范围包括灯具更换、线缆检修与智能控制柜维护。",
        "施工组织：分为四个作业班组，夜间作业为主，避开交通高峰时段。",
        "质量保证：执行三级检验制度，材料进场复检、过程巡检、竣工验收。",
        "安全措施：作业区域设置警示标志，高处作业系安全带，临时用电由持证电工负责。",
        "文明施工：每日清理作业面，噪声控制在夜间 45 分贝以下。",
        "应急预案：遇台风暴雨等极端天气，立即停止作业并巡查线路。",
        "人员配置：项目经理 1 人、技术负责人 1 人、安全员 2 人、作业人员 18 人。",
        "机械设备：工程车 2 辆、升降平台 2 台、检测仪器 1 套。",
        "工期安排：总工期 90 日历天，分三个阶段推进。",
        "售后服务：质保期 2 年，接到报修后 2 小时内到场。",
        "联系人：李某；联系电话：13900139000；电子邮箱：lianxi@bingxu.example",
    ]
    # 图片段落都放在第 16 段：两家文件的图片位置一致，图片指纹与位置都能对上
    write_docx(
        OUT / "bid_C.docx",
        f"{BIDDER_C} 技术标（测试样本）",
        [("技术标正文", paragraphs_c), ("附件：授权委托书（扫描件）", [])],
        picture=image,
    )
    patch_docx(
        OUT / "bid_C.docx",
        author="李工",
        last_modified_by="李工",
        company=BIDDER_C,
        created="2026-01-08T15:20:00Z",
        modified="2026-01-08T17:05:00Z",
        rsids=[f"00C3D4{i:02X}" for i in range(12)],
    )

    # 丁：独立编写，但附件清单里混进了丙的授权委托书扫描件（文件相互混装）
    paragraphs_d = [
        f"投标文件编制说明：本技术标由{BIDDER_D}独立编制，未使用其他单位的成果。",
        "工程概况：本项目为路灯电费及运维费专项大修，作业面分布在四条主干道与六个小区。",
        "施工组织：按路段划分三个作业队，先地下管线核查、后灯具更换、再控制系统联调。",
        "质量保证：灯具进场逐批抽检，整改闭环由质量员签字确认后销项。",
        "安全措施：占道作业办理临时占路手续，作业区两端各设一名交通协管员。",
        "文明施工：作业车辆每日清洗，废弃灯管统一回收交有资质单位处置。",
        "应急预案：高温天气调整作业时段，台风预警后 2 小时内完成线路特巡。",
        "人员配置：项目经理 1 人、技术负责人 1 人、安全员 1 人、作业人员 22 人。",
        "机械设备：工程车 3 辆、高空作业车 2 台、绝缘电阻测试仪 2 台。",
        "工期安排：总工期 90 日历天，其中灯具更换 60 天、联调 20 天、收尾 10 天。",
        "售后服务：质保期 2 年，接到报修后 2 小时内到场，48 小时内修复。",
        f"附件 3：授权委托书（扫描件），出具单位：{BIDDER_C}。",
        "联系人：孙某；联系电话：13700137000；电子邮箱：lianxi@dinghai.example",
    ]
    write_docx(
        OUT / "bid_D.docx",
        f"{BIDDER_D} 技术标（测试样本）",
        [("技术标正文", paragraphs_d)],
        picture=image,
    )
    patch_docx(
        OUT / "bid_D.docx",
        author="王工",
        last_modified_by="王工",
        company=BIDDER_D,
        created="2026-01-09T11:30:00Z",
        modified="2026-01-09T11:52:00Z",
        rsids=[f"00D5E6{i:02X}" for i in range(12)],
    )

    # 戊：独立编写，与乙是关联企业（同一实际控制人，见外部数据快照），文字与属性都不同
    paragraphs_e = [
        f"投标文件编制说明：本技术标由{BIDDER_E}独立编制。",
        "工程概况：本项目为路灯电费及运维费专项大修，重点是老化灯具替换与能耗监测终端加装。",
        "施工组织：采用流水作业，每条道路先做样板段，验收合格后再全面铺开。",
        "质量保证：关键工序旁站监督，隐蔽工程留存影像资料备查。",
        "安全措施：夜间作业配备反光背心与警示灯，吊装作业由持证指挥人员统一指挥。",
        "文明施工：施工告示提前三天张贴，投诉响应不超过 4 小时。",
        "应急预案：发现漏电隐患立即断电并上报，处置完成后书面记录。",
        "人员配置：项目经理 1 人、技术负责人 1 人、安全员 2 人、作业人员 16 人。",
        "机械设备：工程车 2 辆、升降平台 1 台、照度计 2 台。",
        "工期安排：总工期 90 日历天，样板段 10 天、主体 70 天、验收 10 天。",
        "售后服务：质保期 2 年，接到报修后 2 小时内到场。",
        "联系人：周某；联系电话：13600136000；电子邮箱：lianxi@wuzi.example",
    ]
    write_docx(OUT / "bid_E.docx", f"{BIDDER_E} 技术标（测试样本）", [("技术标正文", paragraphs_e)])
    patch_docx(
        OUT / "bid_E.docx",
        author="赵工",
        last_modified_by="赵工",
        company=BIDDER_E,
        created="2026-01-11T14:05:00Z",
        modified="2026-01-11T14:38:00Z",
        rsids=[f"00E7F8{i:02X}" for i in range(12)],
    )
    image.unlink(missing_ok=True)
    print(
        f"投标文件：甲 {len(paragraphs_a)} 段、乙 {len(paragraphs_b)} 段、丙 {len(paragraphs_c)} 段、"
        f"丁 {len(paragraphs_d)} 段、戊 {len(paragraphs_e)} 段"
    )
    # pymupdf 只是为了确认图片能被解码；不导入后端模块
    with pymupdf.open(stream=media_blobs(OUT / "bid_C.docx")[0], filetype="image") as picture:
        pixmap = picture[0].get_pixmap()
    assert pixmap.width >= 64 and pixmap.height >= 64, "授权委托书图片太小，取不到指纹"


def build_platform() -> None:
    # 旧的三家平台表保留原样：答案 M05、M09、M11、M12 按它写的，含义不变
    (OUT / "platform_opening.csv").write_text(
        "投标人,投标报价（元）,上传IP,上传时间,制作机器码,保证金转出账户\n"
        f"{BIDDER_A},9865000,10.20.30.41,2026-01-12 09:31:02,MACHINE-01,6222-0001\n"
        f"{BIDDER_B},9890000,10.20.30.41,2026-01-12 09:33:47,MACHINE-01,6222-0001\n"
        f"{BIDDER_C},9915000,10.20.31.77,2026-01-12 09:40:15,MACHINE-02,6222-0009\n",
        encoding="utf-8-sig",
    )

    # 主样例的平台导出表：五家投标人，列名照真实交易平台的开标一览表写，
    # 领域包里的列名映射能认出这几列（换一份列名不同的表只改领域包）。
    # 甲乙同 IP、同制作机器码、同保证金转出账户（法定“视为串通”情形）；
    # 乙戊共用一把加密锁（关联企业的常见表现）；甲乙丙三家报价等差，戊的报价是乙的 1.02 倍。
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "开标一览表"
    sheet.append(
        [
            "投标人名称",
            "统一社会信用代码",
            "投标报价（元）",
            "上传IP地址",
            "文件制作机器码",
            "文件创建标识码",
            "加密锁号",
            "投标保证金转出账户",
            "投标文件上传时间",
        ]
    )
    for name, price, ip, machine, created, lock, account, uploaded in (
        (BIDDER_A, 9865000, "10.20.30.41", "MACHINE-01", "CREATE-01", "LOCK-01", "6222-0001-0001", "2026-01-12 09:31:02"),
        (BIDDER_B, 9890000, "10.20.30.41", "MACHINE-01", "CREATE-02", "LOCK-02", "6222-0001-0001", "2026-01-12 09:33:47"),
        (BIDDER_C, 9915000, "10.20.31.77", "MACHINE-02", "CREATE-03", "LOCK-03", "6222-0009-0009", "2026-01-12 09:40:15"),
        (BIDDER_D, 9938000, "10.20.32.15", "MACHINE-03", "CREATE-04", "LOCK-04", "6222-0015-0015", "2026-01-12 09:47:26"),
        (BIDDER_E, 10087800, "10.20.33.88", "MACHINE-04", "CREATE-05", "LOCK-02", "6222-0018-0018", "2026-01-12 09:52:41"),
    ):
        sheet.append([name, CREDIT_CODES[name], price, ip, machine, created, lock, account, uploaded])
    book.save(str(OUT / "platform_opening_5.xlsx"))
    print("平台数据：开标记录 3 行（旧表）+ 5 行（主样例开标一览表）")


def build_external_snapshot() -> None:
    """外部企业数据快照：一行一家企业，含“企业名称”列，可直接导入外部数据的快照。

    乙与戊是关联企业：同一实际控制人、同一股东、同一注册地址与联系电话，并有两个共同参投项目。
    """
    header = [
        "企业名称",
        "统一社会信用代码",
        "法定代表人",
        "股东",
        "实际控制人",
        "主要高管",
        "注册地址",
        "联系电话",
        "电子邮箱域名",
        "历史共同投标项目",
        "数据截至",
        "数据说明",
    ]
    rows = [
        [
            BIDDER_A,
            CREDIT_CODES[BIDDER_A],
            "陈某",
            "上海甲辰控股有限公司",
            "陈某",
            "陈某；钱某",
            "上海市浦东新区张江路 100 号",
            "021-58880001",
            "jiachen.example",
            "无",
            "2026-12-01",
            "演示数据，仅供演示，非真实信息",
        ],
        [
            BIDDER_B,
            CREDIT_CODES[BIDDER_B],
            "吴某",
            "上海乙巳投资管理有限公司",
            "吴某",
            "吴某；冯某",
            "上海市浦东新区金科路 288 号",
            "021-58880002",
            "yisi.example",
            "2025 年浦东新区路灯电费及运维费项目；2024 年奉贤区城市道路路灯维护项目",
            "2026-12-01",
            "演示数据，仅供演示，非真实信息",
        ],
        [
            BIDDER_C,
            CREDIT_CODES[BIDDER_C],
            "郑某",
            "上海丙戌照明科技有限公司职工持股平台",
            "郑某",
            "郑某；卫某",
            "上海市闵行区申虹路 66 号",
            "021-58880003",
            "bingxu.example",
            "无",
            "2026-12-01",
            "演示数据，仅供演示，非真实信息",
        ],
        [
            BIDDER_D,
            CREDIT_CODES[BIDDER_D],
            "孙某",
            "孙某",
            "孙某",
            "孙某；蒋某",
            "上海市宝山区友谊路 500 号",
            "021-58880004",
            "dinghai.example",
            "无",
            "2026-12-01",
            "演示数据，仅供演示，非真实信息",
        ],
        [
            BIDDER_E,
            CREDIT_CODES[BIDDER_E],
            "吴某",
            "上海乙巳投资管理有限公司",
            "吴某",
            "吴某；韩某",
            "上海市浦东新区金科路 288 号",
            "021-58880002",
            "wuzi.example",
            "2025 年浦东新区路灯电费及运维费项目；2024 年奉贤区城市道路路灯维护项目",
            "2026-12-01",
            "演示数据，仅供演示，非真实信息",
        ],
    ]
    lines = [",".join(header)]
    for row in rows:
        # 单元格里的顿号、分号都不是分隔符；含逗号的单元格按 CSV 规则加引号
        lines.append(",".join(f'"{cell}"' if "," in cell else cell for cell in row))
    (OUT / "external_company_snapshot.csv").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    print(f"外部数据快照：{len(rows)} 家企业，其中乙与戊为关联企业")


def build_evaluation() -> None:
    """评标打分表：专家三给戊的分数明显高于其他专家（专家倾向线索）。"""
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "评标打分表"
    sheet.append(["投标人名称", "专家一", "专家二", "专家三", "专家四", "专家五", "合计", "备注"])
    for name, scores in (
        (BIDDER_A, (82, 84, 83, 81, 85)),
        (BIDDER_B, (80, 79, 81, 80, 78)),
        (BIDDER_C, (86, 85, 84, 87, 86)),
        (BIDDER_D, (83, 82, 84, 82, 83)),
        (BIDDER_E, (81, 80, 95, 79, 80)),
    ):
        sheet.append([name, *scores, sum(scores), "演示数据，仅供演示"])
    book.save(str(OUT / "evaluation_scores.xlsx"))
    print("评标资料：打分表 5 行（专家三对戊的评分明显偏高）")


def build_anomalies() -> None:
    """异常用例：扫描件、外链附件、版本冲突各一份；模型不可用是运行状态，不出文件。"""
    import pymupdf

    # 扫描件：整页只有图片、没有文本层，靠文字识别才能读出条款
    draft = pymupdf.open()
    page = draft.new_page(width=595, height=842)
    y = 90
    for line in (
        "第二章 投标人须知（扫描件）",
        "投标人须在上海市浦东新区注册成立，",
        "或在浦东新区设有分支机构。",
        "投标人须具有独立承担民事责任的能力。",
        "投标截止时间：2026 年 1 月 15 日 9 时 30 分。",
    ):
        page.insert_text((60, y), line, fontname="china-ss", fontsize=15)
        y += 40
    pixmap = page.get_pixmap(dpi=150)
    draft.close()
    scanned = pymupdf.open()
    target = scanned.new_page(width=595, height=842)
    target.insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=pixmap)
    scanned.save(str(OUT / "anomaly_scan.pdf"))
    scanned.close()

    write_docx(
        OUT / "anomaly_link_attachment.docx",
        "招标文件附件清单（外链附件）",
        [
            (
                "附件获取方式",
                [
                    "本项目灯具技术参数一览表与工程量清单不随招标文件发放，请自行下载。",
                    "下载地址：https://pan.example.com/s/demo-attachment（演示链接，非真实地址）。",
                    "提取码：demo。附件内容以招标人最终发布的版本为准。",
                ],
            )
        ],
    )

    write_docx(
        OUT / "anomaly_tender_v1.docx",
        "招标文件（第一版）",
        [("第六章 合同条款", ["本项目质保期为 2 年，自竣工验收合格之日起算。", "中标人应在收到中标通知书后 30 日内签订合同。"])],
    )
    write_docx(
        OUT / "anomaly_tender_v2.docx",
        "招标文件（第二版）",
        [("第六章 合同条款", ["本项目质保期为 3 年，自竣工验收合格之日起算。", "中标人应在收到中标通知书后 30 日内签订合同。"])],
    )
    print("异常用例：扫描件 1 份、外链附件 1 份、版本冲突 2 份")


def verify(rules: list[dict]) -> None:
    """生成后自检：植入条款命中对应规则，对照条款一条都不命中，文件大小不超限。"""
    for rule_id, _heading, text in PLANTED:
        assert rule_id in match(text, rules), f"植入条款没有命中 {rule_id}：{text[:30]}"
    for _heading, text in [*CONTRADICTIONS, *POLICY]:
        for piece in split_sentences(text):
            assert match(piece, rules) == [], f"对照条款被规则命中：{piece[:30]}"
    for path in sorted(OUT.iterdir()):
        size = path.stat().st_size
        assert size <= MAX_BYTES, f"{path.name} 超过 2 MB：{size}"
    # 丙与丁的文件里必须是同一张图；甲乙戊的文件里没有图
    assert media_blobs(OUT / "bid_C.docx") == media_blobs(OUT / "bid_D.docx"), "丙与丁的授权委托书图片不一致"
    for name in ("bid_A.docx", "bid_B.docx", "bid_E.docx"):
        assert not media_blobs(OUT / name), f"{name} 里不该有图片"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rules = load_rules()
    build_tender(rules)
    build_bids()
    build_platform()
    build_external_snapshot()
    build_evaluation()
    build_anomalies()
    verify(rules)
    print(f"输出目录：{OUT}")


if __name__ == "__main__":
    main()
