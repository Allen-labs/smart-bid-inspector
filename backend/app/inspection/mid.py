"""投标文件审查：围标串标分析。

规则比对是确定性的：文档属性、联系人、文本相似、混装、报价规律、上传 IP。
比对出的弱信号与需要排除公共素材的线索再交给模型研判：模型只回答“是否另有合理解释”，
不抬高等级到最高档；强证据（制作机器码、保证金账户、文件混装）不送模型。
每一类都先排除模板与公共说明，再判断；只有一家投标文件时不做跨主体判断。
"""

from __future__ import annotations

import asyncio
import csv
import logging
import re
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations

from app.inspection import fusion, pair_judge, scoring
from app.inspection import policy as policy_module
from app.inspection import rule_state as rule_state_module
from app.inspection.common import Draft, Evidence, Loaded
from app.inspection.recorder import Recorder
from app.inspection.rules import MidConfig, load_mid_config
from app.inspection.tools import Clause, ToolRunner, verify_quote
from app.inspection.units import Unit, split_units
from app.llm import client
from app.pipeline.parsing import parse
from app.providers import registry

log = logging.getLogger("inspector")


# 规则、等级、依据、强度、阈值、平台表列名映射都来自领域包，代码里不写死
MID: MidConfig = load_mid_config()
CATEGORY = {rule.category: rule.category_name for rule in MID.rules.values()}
BASIS = {rule_id: rule.basis for rule_id, rule in MID.rules.items()}
# 法定“视为串通”或等同强证据的规则：单独即可定高档，不送模型
STRONG_RULES = {rule_id for rule_id, rule in MID.rules.items() if rule.strength == "strong"}
# 即使等级高也需要排除公共素材的线索
MODEL_REVIEW_RULES = {rule_id for rule_id, rule in MID.rules.items() if rule.model_review}
# 平台导出表的列名映射：换一份列名不同的表只改领域包
PLATFORM_COLUMNS = MID.platform_columns

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
LANDLINE_RE = re.compile(r"(?<!\d)(0\d{2,3}-\d{7,8})(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
NAME_LABEL_RE = re.compile(
    r"(?:项目负责人|项目经理|联系人|授权代表|法定代表人|技术负责人|安全负责人)\s*[:：]\s*([\u4e00-\u9fa5]{2,4})"
)
# 软件默认用户名不算“同一人编制”的证据
DEFAULT_AUTHORS = {
    str(name).lower()
    for name in MID.defaults.get(
        "default_authors",
        ["administrator", "admin", "user", "unknown", "microsoft", "microsoft office user", "wps", "libreoffice"],
    )
}

SIMILAR_THRESHOLD = float(MID.defaults.get("similar_threshold", 0.85))
MIN_SIMILAR_LENGTH = int(MID.defaults.get("min_similar_length", 40))
TIME_WINDOW_MINUTES = int(MID.defaults.get("time_window_minutes", 10))

# 上限与并发从 config/llm.yaml 读；配置没写就用这里的默认值
MAX_MODEL_REVIEW = client.limit("mid_max_reviews", 12)  # 单次研判上限；超出部分只给规则结论
JUDGE_CONCURRENCY = client.limit("mid_concurrency", 4)
MAX_FAILURES = client.limit("max_consecutive_failures", 3)  # 连续失败到这个次数就停用模型
MID_ORDER = {"重点核查": 3, "疑似异常": 2, "一般关注": 1}


@dataclass
class BidFile:
    doc: Loaded
    units: list[Unit]
    grams: list[tuple[Unit, set[str]]]
    phones: set[str]
    emails: set[str]
    ids: set[str]
    names: set[str]
    text: str
    # 图片指纹与位置：("哈希", "page" | "para", 序号)。Word 没有页码，位置记成第几段
    images: list[tuple[str, str, int]] = field(default_factory=list)


def _ahash(pix) -> str | None:
    """8×8 灰度均值哈希：把图分成 64 格取平均亮度，与均值比较得到 64 位指纹。

    直接在原图上抽样，不做缩放（PyMuPDF 的 shrink 只接受 2 的幂，结果不可控）。
    """
    import pymupdf

    if pix.n - pix.alpha >= 4:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    width, height, channels, stride, samples = pix.width, pix.height, pix.n, pix.stride, pix.samples
    if width < 8 or height < 8:
        return None
    cells: list[float] = []
    for row in range(8):
        y0, y1 = row * height // 8, max(row * height // 8 + 1, (row + 1) * height // 8)
        step_y = max(1, (y1 - y0) // 4)
        for col in range(8):
            x0, x1 = col * width // 8, max(col * width // 8 + 1, (col + 1) * width // 8)
            step_x = max(1, (x1 - x0) // 4)
            total = count = 0
            for y in range(y0, y1, step_y):
                for x in range(x0, x1, step_x):
                    offset = y * stride + x * channels
                    total += 0.299 * samples[offset] + 0.587 * samples[offset + 1] + 0.114 * samples[offset + 2]
                    count += 1
            cells.append(total / max(1, count))
    mean = sum(cells) / len(cells)
    if max(cells) - min(cells) < 12:  # 纯色或近似空白，不算证据
        return None
    bits = "".join("1" if value >= mean else "0" for value in cells)
    return f"{int(bits, 2):016x}"


def image_hashes(path) -> list[tuple[str, str, int]]:
    """提取文档里的图片并算哈希，同时记下位置：("哈希", "page" | "para", 序号)。

    PDF 按页取图；Word 没有页码，位置记成第几段——报告里据此写“第 N 段”，不写假页码。
    """
    import pymupdf

    hashes: list[tuple[str, str, int]] = []
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            with pymupdf.open(str(path)) as doc:
                for page_no, page in enumerate(doc, start=1):
                    for info in page.get_images(full=True):
                        try:
                            pix = pymupdf.Pixmap(doc, info[0])
                        except Exception:  # noqa: BLE001 - 坏图跳过
                            continue
                        if pix.width >= 64 and pix.height >= 64 and (value := _ahash(pix)):
                            hashes.append((value, "page", page_no))
        elif suffix == ".docx":
            hashes.extend(_docx_image_hashes(path))
    except Exception:  # noqa: BLE001 - 取不到图片不影响其他比对
        return []
    return hashes


def _docx_image_hashes(path) -> list[tuple[str, str, int]]:
    """Word 里的图片：按文档顺序数段落，记下图片所在的段号。"""
    import pymupdf
    from docx import Document
    from docx.oxml.ns import qn

    document = Document(str(path))
    found: list[tuple[str, str, int]] = []
    for para_no, paragraph in enumerate(document.element.body.iter(qn("w:p")), start=1):
        for blip in paragraph.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            part = document.part.related_parts.get(rid) if rid else None
            data = getattr(part, "blob", b"") if part is not None else b""
            if len(data) < 1024:  # 太小的图（图标、线条）不算证据
                continue
            try:
                with pymupdf.open(stream=data, filetype="image") as image:
                    pix = image[0].get_pixmap()
            except Exception:  # noqa: BLE001 - 非位图跳过
                continue
            if pix.width >= 64 and pix.height >= 64 and (value := _ahash(pix)):
                found.append((value, "para", para_no))
    return found


def _hashes(images: list) -> set[str]:
    """图片指纹集合。兼容只给哈希的旧调用方（测试里直接传列表）。"""
    return {item[0] if isinstance(item, tuple) else item for item in images}


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _grams(text: str, n: int = 4) -> set[str]:
    s = _norm(text)
    return {s[i : i + n] for i in range(len(s) - n + 1)} if len(s) >= n else {s}


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _contacts(text: str) -> tuple[set[str], set[str], set[str], set[str]]:
    phones = set(PHONE_RE.findall(text)) | set(LANDLINE_RE.findall(text))
    emails = {e.lower() for e in EMAIL_RE.findall(text)}
    ids = set(ID_RE.findall(text))
    names = set(NAME_LABEL_RE.findall(text))
    return phones, emails, ids, names


def _meta_evidence(doc: Loaded, label: str, value: str) -> Evidence:
    return doc.evidence(0, None, f"文档属性 · {label}：{value}")


def _iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _read_platform(path, *, document_id: str = "", file_name: str = "") -> list[dict[str, str]]:
    """读平台导出表：CSV 直接读，Excel 走统一解析器。

    每行带上来源文件的编号与文件名（键以 __ 开头，分析时不会当作列）。
    证据要能回到原件，就必须知道这一行来自哪份上传文件——之前这里是空串，
    导致平台数据的线索全都“回不到原件”。
    """
    meta = {"__document_id__": document_id, "__file_name__": file_name or path.name}
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            return [
                {**{k: (v or "").strip() for k, v in row.items() if k}, **meta} for row in reader
            ]
    # Excel 解析器每个工作表按行出块：先按工作表把行收齐，第一行当表头
    doc = parse(path)
    by_sheet: dict[int, list[list[str]]] = {}
    for block in doc.blocks:
        if block.kind == "table" and block.table:
            by_sheet.setdefault(block.page_no, []).extend([str(cell) for cell in row] for row in block.table)
    rows: list[dict[str, str]] = []
    for sheet_rows in by_sheet.values():
        if len(sheet_rows) < 2:
            continue
        header = [cell.strip() for cell in sheet_rows[0]]
        for line in sheet_rows[1:]:
            if not any(cell.strip() for cell in line):
                continue
            row = {header[i]: (line[i] if i < len(line) else "").strip() for i in range(len(header)) if header[i]}
            row.update(meta)
            rows.append(row)
    return rows


def _column(rows: list[dict[str, str]], *keys: str) -> str | None:
    if not rows:
        return None
    for header in rows[0]:
        if any(key in header for key in keys):
            return header
    return None


def _price(raw: str) -> float | None:
    cleaned = re.sub(r"[^\d.]", "", raw or "")
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _draft(
    rule_id: str,
    title: str,
    grade: str,
    reason: str,
    evidence: list[Evidence],
    suggestion: str,
    confidence: float,
    other_explanations: str = "",
) -> Draft:
    """一条线索草稿。other_explanations 不传时用文档属性类线索的默认解释；报价类线索要写自己的。"""
    rule = MID.rules.get(rule_id)
    category = rule.category if rule else rule_id.split("-")[0]
    return Draft(
        rule_id=rule_id,
        category=category,
        category_name=rule.category_name if rule else CATEGORY.get(category, category),
        title=title,
        grade=grade,
        basis=rule.basis if rule else BASIS.get(rule_id, ""),
        reason=reason,
        evidence=evidence,
        suggestion=suggestion,
        confidence=confidence,
        other_explanations=other_explanations
        or "已排除招标文件模板与软件默认用户名；仍需核对是否为同一打印店或平台统一转换。",
        rule_strength=rule.strength if rule else ("strong" if rule_id in STRONG_RULES else "weak"),
    )


def _same_bidder(a: BidFile, b: BidFile) -> bool:
    """两份文件是否属于同一家投标人。比对函数自身也用它兜底，不只靠调用层过滤。"""
    return _bidder_key(a) == _bidder_key(b)


def _compare_metadata(a: BidFile, b: BidFile) -> list[Draft]:
    if _same_bidder(a, b):
        # 同一家的两份文件，属性一致是正常的，不能当作"同人编制"
        return []
    ma, mb = a.doc.parsed.metadata, b.doc.parsed.metadata
    dims: list[tuple[str, str, Evidence, Evidence]] = []

    author = (ma.author or "").strip()
    if (
        author
        and author.lower() not in DEFAULT_AUTHORS
        and (author == (mb.author or "").strip() or author == (mb.last_modified_by or "").strip())
    ):
        dims.append(
            (
                "B1-01",
                "文档作者或最后保存者相同",
                _meta_evidence(a.doc, "作者", author),
                _meta_evidence(b.doc, "作者", author),
            )
        )
    elif (
        ma.last_modified_by
        and ma.last_modified_by == mb.last_modified_by
        and ma.last_modified_by.lower() not in DEFAULT_AUTHORS
    ):
        who = ma.last_modified_by
        dims.append(
            (
                "B1-01",
                "文档最后保存者相同",
                _meta_evidence(a.doc, "最后保存者", who),
                _meta_evidence(b.doc, "最后保存者", who),
            )
        )

    company = (ma.company or "").strip()
    # 相同即可疑：至少有一家的属性不是自己的名称
    if (
        company
        and company == (mb.company or "").strip()
        and (company != a.doc.bidder_name or company != b.doc.bidder_name)
    ):
        dims.append(
            (
                "B1-02",
                "文档公司属性相同，且与投标人名称不符",
                _meta_evidence(a.doc, "公司", company),
                _meta_evidence(b.doc, "公司", company),
            )
        )

    for label, ta, tb in (("创建时间", ma.created, mb.created), ("修改时间", ma.modified, mb.modified)):
        da, db = _iso(ta), _iso(tb)
        if da and db and abs((da - db).total_seconds()) <= TIME_WINDOW_MINUTES * 60:
            minutes = round(abs((da - db).total_seconds()) / 60, 1)
            dims.append(
                (
                    "B1-03",
                    f"文档{label}相差 {minutes} 分钟",
                    _meta_evidence(a.doc, label, str(ta)),
                    _meta_evidence(b.doc, label, str(tb)),
                )
            )
            break

    sa, sb = set(ma.rsid_set), set(mb.rsid_set)
    if len(sa) >= 10 and len(sb) >= 10:
        overlap = _jaccard(sa, sb)
        if overlap >= 0.5:
            dims.append(
                (
                    "B1-04",
                    f"编辑会话标识重合度 {overlap:.0%}（各 {len(sa)}、{len(sb)} 个）",
                    _meta_evidence(a.doc, "编辑会话标识数", str(len(sa))),
                    _meta_evidence(b.doc, "编辑会话标识数", str(len(sb))),
                )
            )

    if not dims:
        return []
    grade = "重点核查" if len(dims) >= 2 else "一般关注"
    pair = f"{a.doc.bidder_name}、{b.doc.bidder_name}"
    return [
        _draft(
            rule_id,
            f"{title}（{pair}）",
            grade,
            f"{pair} 的投标文件在 {len(dims)} 个文档属性维度上一致：{'；'.join(d[1] for d in dims)}。"
            + ("" if len(dims) >= 2 else "单一维度一致属于弱信号，需排除同一打印店、平台统一转换等情形。"),
            [ea, eb],
            "核对两份文件的原始提交件与制作过程，确认是否由同一单位或个人编制。",
            0.9 if len(dims) >= 2 else 0.55,
        )
        for rule_id, title, ea, eb in dims
    ]


def _contact_evidence(file: BidFile, needles: list[str]) -> list[Evidence]:
    """联系方式的证据：取包含该号码、邮箱或姓名的原文段落，页码与坐标来自解析层。"""
    evidence: list[Evidence] = []
    for needle in needles:
        unit = next((u for u in file.units if needle in u.text), None)
        if unit is not None:
            evidence.append(file.doc.evidence(unit.page_no, unit.bbox, unit.text[:160]))
    if not evidence:
        evidence.append(file.doc.evidence(0, None, "正文中未找到对应原文（可能只在图片或附件里），需人工核对"))
    return evidence


def _compare_contacts(a: BidFile, b: BidFile) -> list[Draft]:
    if _same_bidder(a, b):
        # 同一家两份文件联系方式相同是正常的，不能当成"两家联系人一致"
        return []
    pair = f"{a.doc.bidder_name}、{b.doc.bidder_name}"
    drafts: list[Draft] = []
    names = a.names & b.names
    phones = a.phones & b.phones
    emails = a.emails & b.emails
    ids = a.ids & b.ids
    if names:
        name = sorted(names)[0]
        both = bool(phones or emails or ids)
        drafts.append(
            _draft(
                "B2-02",
                f"项目成员或联系人姓名相同（{pair}）",
                "重点核查" if both else "一般关注",
                f"两家投标文件中的项目成员或联系人姓名相同：{name}。"
                + ("且联系方式也相同。" if both else "仅姓名相同，记为同名待核，不能据此认定是同一人。"),
                [*_contact_evidence(a, [name]), *_contact_evidence(b, [name])],
                "核对身份证号、社保缴纳单位与授权委托书，确认是否为同一人。",
                0.85 if both else 0.5,
            )
        )
    if phones or emails or ids:
        items = (
            [f"电话 {p}" for p in sorted(phones)]
            + [f"邮箱 {e}" for e in sorted(emails)]
            + [f"证件号 {i[:6]}****" for i in sorted(ids)]
        )
        needles = sorted(phones) + sorted(emails) + sorted(ids)
        drafts.append(
            _draft(
                "B2-03",
                f"联系方式相同（{pair}）",
                "重点核查" if names else "疑似异常",
                f"两家投标文件出现相同的联系方式：{'、'.join(items)}。",
                [*_contact_evidence(a, needles), *_contact_evidence(b, needles)],
                "核对联系方式归属，确认是否由同一人员或同一单位办理投标事宜。",
                0.85 if names else 0.7,
            )
        )
    return drafts


def _compare_text(a: BidFile, b: BidFile, template: set[str]) -> Draft | None:
    if _same_bidder(a, b):
        # 同一家的两份文件本来就该相似
        return None
    pairs: list[tuple[Unit, Unit, float]] = []
    for ua, sa in a.grams:
        for ub, sb in b.grams:
            if not 0.7 <= len(ua.text) / max(1, len(ub.text)) <= 1.4:
                continue
            score = _jaccard(sa, sb)
            if score >= SIMILAR_THRESHOLD:
                pairs.append((ua, ub, score))
    if not pairs:
        return None
    total = min(len(a.grams), len(b.grams)) or 1
    ratio = len(pairs) / total
    pairs.sort(key=lambda item: (-len(item[0].text), -item[2]))
    evidence: list[Evidence] = []
    for ua, ub, _score in pairs[:3]:
        evidence.append(a.doc.evidence(ua.page_no, ua.bbox, ua.text[:160]))
        evidence.append(b.doc.evidence(ub.page_no, ub.bbox, ub.text[:160]))
    pair = f"{a.doc.bidder_name}、{b.doc.bidder_name}"
    return _draft(
        "B3-01",
        f"自主章节文本高度相似（{pair}）",
        "重点核查" if ratio >= 0.5 else "疑似异常",
        f"{pair} 的投标文件有 {len(pairs)} 段文字高度相似（相似度不低于 {SIMILAR_THRESHOLD:.0%}），"
        f"占可比对段落的 {ratio:.0%}。已排除招标文件模板内容。",
        evidence,
        "核对相似段落是否为招标文件强制照录内容或厂商公共说明；排除后仍相似的，按同一编制处理。",
        0.9 if ratio >= 0.5 else 0.7,
    )


def _image_evidence(file: BidFile, shared: list[str]) -> Evidence:
    """图片证据：位置来自解析层——PDF 记页码，Word 没有页码就记第几段。"""
    first = shared[0]
    ref = next((item for item in file.images if (item[0] if isinstance(item, tuple) else item) == first), None)
    quote = f"内容相同的图片 {len(shared)} 张（已排除招标文件模板中的图片）"
    if isinstance(ref, tuple) and ref[1] == "page":
        return file.doc.evidence(ref[2], None, quote)
    if isinstance(ref, tuple):
        return file.doc.evidence(0, None, quote, para_no=ref[2])
    return file.doc.evidence(0, None, quote)


def _compare_images(a: BidFile, b: BidFile, template: set[str]) -> Draft | None:
    """两家文件里出现内容相同的图片（排除招标文件模板里的图）。"""
    if _same_bidder(a, b):
        # 同一家的两份文件共用图片是正常的
        return None
    shared = sorted(_hashes(a.images) & _hashes(b.images) - _hashes(template))
    if not shared:
        return None
    pair = f"{a.doc.bidder_name}、{b.doc.bidder_name}"
    return _draft(
        "B3-04",
        f"投标文件中出现相同图片（{pair}）",
        "重点核查" if len(shared) >= 3 else "疑似异常",
        f"{pair} 的投标文件里有 {len(shared)} 张图片内容相同。已排除招标文件模板中的图片；仍需排除通用产品图与厂商公共素材。",
        [_image_evidence(a, shared), _image_evidence(b, shared)],
        "逐张核对图片内容，确认是否为通用产品图；排除后仍相同的，按同一编制处理。",
        0.85 if len(shared) >= 3 else 0.65,
    )


def _compare_mixing(a: BidFile, b: BidFile) -> Draft | None:
    """一方的文件里出现了另一方的公司名称：相互混装。两个方向都要查。"""
    if _same_bidder(a, b):
        # 同一家的两份文件出现自己的名字不算混装
        return None
    for host, guest in ((a, b), (b, a)):
        other = (guest.doc.bidder_name or "").strip()
        if not other or other == host.doc.bidder_name or other not in host.text:
            continue
        unit = next((u for u in host.units if other in u.text), None)
        if unit is None:
            continue
        return _draft(
            "B4-01",
            f"投标文件中出现他方公司名称（{host.doc.bidder_name} 的文件含 {other}）",
            "重点核查",
            f"{host.doc.bidder_name} 的投标文件中出现了 {other} 的名称，属于文件相互混装的典型表现。",
            [host.doc.evidence(unit.page_no, unit.bbox, unit.text[:160])],
            "回看原始提交件，确认是否为下载、合并、归档时的错放。",
            0.9,
        )
    return None


def _group_by_header(rows: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    """按表头签名把行分组：一份 xlsx 与一份 csv 的列不一样，混在一起分析必然出错。"""
    groups: dict[tuple[str, ...], list[dict[str, str]]] = {}
    for row in rows:
        signature = tuple(key for key in row if key and not key.startswith("__"))
        groups.setdefault(signature, []).append(row)
    return [group for group in groups.values() if group]


def _bidder_key(file: BidFile) -> str:
    """同一家投标人的判定键。

    优先用投标人编号；没有编号（例如自由上传、未挂到投标人档案）时退回公司名。
    比对必须按投标人做，不能按文档做：一家上传"技术标 + 商务标 + 报价文件"很常见，
    拿同一家的两份文件互相比对，会报出"甲公司、甲公司 联系方式相同"这种荒唐结论。
    """
    if file.doc.bidder_id:
        return f"id:{file.doc.bidder_id}"
    return f"name:{(file.doc.bidder_name or '').strip()}"


def _platform_bidder_key(row: dict[str, str], name_col: str) -> str:
    """平台表的一行属于哪家投标人。名称做了归一，避免全半角/空格差异被当成两家。"""
    return _norm(row.get(name_col, ""))


def _analyse_platform(rows: list[dict[str, str]], bids: list[BidFile]) -> list[Draft]:
    """平台导出表分析。多份文件的表头不同，逐组处理，互不干扰。"""
    if not rows:
        return []
    drafts: list[Draft] = []
    for group in _group_by_header(rows):
        drafts.extend(_analyse_platform_group(group, bids))
    return drafts


# 报价统计筛查的两条阈值：单项目、只看开标记录就会算，但只能作提示，不能单独定级。
CLOSE_TOP_GAP = 0.005  # 前两名报价相差不到 0.5%
LOW_DISPERSION_CV = 0.01  # 三家以上报价的变异系数不到 1%
# 纯统计的报价筛查：只提示，不算作“独立事实”，不参与项目评级（见 _clusters 与 _rate）
STATISTICAL_RULES = frozenset({"B3-07", "B3-08"})


def _price_statistics(price_by_bidder: dict[str, tuple[str, float]], platform: Loaded) -> list[Draft]:
    """报价的两条统计筛查：前两名异常接近、报价离散度过低。

    这两条只看开标记录里的数字，不读标书正文；用来提示“值得看一眼分项单价与成本构成”，
    两条都定为“一般关注”（弱信号），不参与把项目推到最高档。
    报价完全相同不在这里报：同价有大量正当解释（框架协议、定额计价），不属于离散度问题。
    """
    prices = sorted(price_by_bidder.values(), key=lambda item: item[1])
    if len(prices) < 2:
        return []
    drafts: list[Draft] = []
    (n1, p1), (n2, p2) = prices[0], prices[1]
    gap = p2 - p1
    if p1 > 0 and 0 < gap < CLOSE_TOP_GAP * p1:
        drafts.append(
            _draft(
                "B3-07",
                f"前两名报价异常接近（{n1}、{n2}）",
                "一般关注",
                f"最低报价 {p1:,.0f} 元与次低报价 {p2:,.0f} 元只差 {gap:,.0f} 元，"
                f"不到最低报价的 {CLOSE_TOP_GAP * 100:.1f}%，竞争性存疑。",
                [
                    platform.evidence(0, None, f"{n} 投标报价 {p:,.0f} 元", bidder_name=n)
                    for n, p in ((n1, p1), (n2, p2))
                ],
                "核对两家的分项单价与成本构成，确认报价差异是否来自真实的技术方案与成本；只有两家投标的项目不足以据此判断。",
                0.45,
                other_explanations=(
                    "市场竞争充分、产品同质化程度高时，前两名报价也可能非常接近；"
                    "本条只提示竞争性存疑，不代表串通，需要结合分项报价与成本构成核实。"
                ),
            )
        )
    if len(prices) >= 3:
        values = [price for _name, price in prices]
        mean = statistics.fmean(values)
        if mean > 0:
            cv = statistics.pstdev(values) / mean
            if 0 < cv < LOW_DISPERSION_CV:
                drafts.append(
                    _draft(
                        "B3-08",
                        f"报价离散度过低（{len(values)} 家）",
                        "一般关注",
                        f"{len(values)} 家投标人的报价都在 {values[0]:,.0f} 元至 {values[-1]:,.0f} 元之间，"
                        f"变异系数只有 {cv * 100:.2f}%，报价集中得不寻常。",
                        [
                            platform.evidence(0, None, f"{n} 投标报价 {p:,.0f} 元", bidder_name=n)
                            for n, p in prices
                        ],
                        "核对各家分项单价是否也高度一致；若分项也几乎相同，再结合文档属性与联系人判断是否同一方编制。",
                        0.4,
                        other_explanations=(
                            "工程定额计价、甲供材占比高、或按招标文件给定公式报价时，各家总价也可能很接近；"
                            "本条只提示离散度异常，需要分项单价佐证。"
                        ),
                    )
                )
    return drafts


def _analyse_platform_group(rows: list[dict[str, str]], bids: list[BidFile]) -> list[Draft]:
    if not rows:
        return []
    # 列名从领域包读：换一份列名不同的平台表只改配置，代码不动
    name_col = _column(rows, *PLATFORM_COLUMNS.get("bidder_name", ("投标人", "供应商", "单位名称")))
    price_col = _column(rows, *PLATFORM_COLUMNS.get("price", ("投标报价", "报价", "总价")))
    ip_col = _column(rows, *PLATFORM_COLUMNS.get("upload_ip", ("上传IP", "IP", "ip", "IP地址")))
    drafts: list[Draft] = []
    platform = Loaded(
        str(rows[0].get("__document_id__") or ""),
        str(rows[0].get("__file_name__") or "平台数据"),
        str(rows[0].get("__file_name__") or "平台数据"),
        "platform",
        path=str(rows[0].get("__file_name__") or ""),
    )

    if price_col and name_col:
        # 报价规律按投标人取一条：平台表可能按标段/包件/轮次出现同一家多行，
        # 不去重会把同一家排出"等差"，还会出现"甲公司、乙公司、甲公司"这种自比。
        price_by_bidder: dict[str, tuple[str, float]] = {}
        for row in rows:
            price = _price(row.get(price_col, ""))
            bidder_label = (row.get(name_col) or "").strip()
            if not price or not bidder_label:
                continue
            key = _platform_bidder_key(row, name_col)
            # 同一家有多个包件时保留首个报价：等差要的是不同投标人之间的梯度，
            # 同一家的多个包件混进来只会制造噪声
            price_by_bidder.setdefault(key, (bidder_label, price))
        prices = sorted(price_by_bidder.values(), key=lambda item: item[1])
        for i in range(len(prices) - 2):
            (n1, p1), (n2, p2), (n3, p3) = prices[i], prices[i + 1], prices[i + 2]
            d1, d2 = p2 - p1, p3 - p2
            # “等差”比的是两个差额本身，不是相对合同额的比例。
            # 以前用平均价的 0.5% 作容差：486 万的项目容差 2.4 万，
            # 差额 6.5 万与 5.3 万（差 1.2 万）也被判成等差，报出了假阳性。
            # 现在要求两个差额之差不超过较小差额的 5%，且差额至少占最低报价的 0.02%
            # （三家报价几乎相同时属于另一类问题，不应当作“规律性差异”；
            #   0.02% 是“确实分了几档”的下限：1200 万的 0.02% 是 2400 元）。
            if d1 <= 0 or d2 <= 0:
                continue
            smaller = min(d1, d2)
            if abs(d1 - d2) <= 0.05 * smaller and smaller >= 0.0002 * p1:
                drafts.append(
                    _draft(
                        "B3-06",
                        f"报价呈等差规律（{n1}、{n2}、{n3}）",
                        "疑似异常",
                        f"三家报价 {p1:,.0f}、{p2:,.0f}、{p3:,.0f} 元，相邻差额分别为 {d1:,.0f} 与 {d2:,.0f} 元，"
                        "差额几乎相等，属于报价呈规律性差异。",
                        [
                            platform.evidence(0, None, f"{n} 投标报价 {p:,.0f} 元", bidder_name=n)
                            for n, p in ((n1, p1), (n2, p2), (n3, p3))
                        ],
                        "核对分项单价是否同样等比或等差，并结合历史报价判断是否为陪标安排。",
                        0.75,
                    )
                )
                break

        # 只做统计、不回原文的两条筛查：前两名接近度、报价离散度
        drafts.extend(_price_statistics(price_by_bidder, platform))

    # 制作机器码、加密锁、创建标识码相同：同人编制的强证据
    for label, column_key, rule_id, grade in (
        ("制作机器码", "machine_code", "B1-06", "重点核查"),
        ("加密锁号", "ca_lock", "B1-06", "重点核查"),
        ("创建标识码", "create_id", "B1-06", "疑似异常"),
        ("保证金转出账户", "deposit_account", "B10-01", "重点核查"),
    ):
        column = _column(rows, *PLATFORM_COLUMNS.get(column_key, ()))
        if not column or not name_col:
            continue
        # 按投标人归并：平台表可能一家多行（多标段/多包件），
        # 不去重会把同一家算成"多家投标人的机器码相同"，直接造假阳性。
        by_value: dict[str, dict[str, str]] = {}
        for row in rows:
            value = row.get(column, "")
            bidder_label = (row.get(name_col) or "").strip()
            if not value or not bidder_label:
                continue
            by_value.setdefault(value, {})[_platform_bidder_key(row, name_col)] = bidder_label
        for value, bidders in by_value.items():
            # 必须至少两家**不同**投标人，才谈得上"相同"
            if len(bidders) < 2:
                continue
            names = list(bidders.values())
            drafts.append(
                _draft(
                    rule_id,
                    f"{label}相同（{'、'.join(names)}）",
                    grade,
                    f"{len(names)} 家投标人的{label}相同（{value}）。"
                    + (
                        "保证金从同一账户转出属于法定“视为串通”情形。"
                        if rule_id == "B10-01"
                        else "需排除同一打印店或平台统一转换。"
                    ),
                    [platform.evidence(0, None, f"{label} {value}", bidder_name=n) for n in names],
                    "核对平台原始导出表与制作环境，确认是否由同一单位或个人办理。",
                    0.85 if grade == "重点核查" else 0.7,
                )
            )

    if ip_col and name_col:
        by_ip: dict[str, dict[str, str]] = {}
        for row in rows:
            ip = row.get(ip_col, "")
            bidder_label = (row.get(name_col) or "").strip()
            if ip and bidder_label:
                by_ip.setdefault(ip, {})[_platform_bidder_key(row, name_col)] = bidder_label
        for ip, bidders in by_ip.items():
            if len(bidders) < 2:
                continue
            names = list(bidders.values())
            drafts.append(
                _draft(
                    "B1-07",
                    f"投标文件上传 IP 相同（{'、'.join(names)}）",
                    "一般关注",
                    f"{len(names)} 家投标人的文件从同一 IP（{ip}）上传。单一信号，需结合制作机器码、创建标识码判断。",
                    [platform.evidence(0, None, f"上传 IP {ip}", bidder_name=n) for n in names],
                    "结合平台导出的机器码、加密锁号与上传时间进一步核实。",
                    0.6,
                )
            )
    return drafts


def _parties(draft: Draft) -> frozenset[str]:
    """这条线索涉及哪些投标人（来自证据，页码与名称都由解析层给）。"""
    return frozenset(str(item.bidder_name).strip() for item in draft.evidence if item.bidder_name)


def _coverage(
    drafts: list[Draft],
    has_platform: bool,
    has_evaluation: bool,
    tender: list[Loaded],
    external: dict[str, bool] | None = None,
) -> list[dict]:
    """九类特征的核查状态。

    对每一类给出：类别、名称、状态（已核 / 未核）、命中条数、缺什么资料。
    “未核”不是没做，而是这一类依赖的资料没上传——必须如实告诉用户，
    否则“已检查 12 条线索”会让人以为八类都查过了。
    企业关联与历史共同投标有没有核，看这个项目有没有对应的外部事实（企业登记信息、历史投标记录）。
    """
    hit_count: dict[str, int] = {}
    for draft in drafts:
        hit_count[draft.category] = hit_count.get(draft.category, 0) + 1

    available = external or {}
    # 类别 → 缺什么资料。空字符串表示本系统只靠上传的投标文件就能判定。
    missing: dict[str, str] = {}
    if not has_platform:
        missing["B1"] = "部分未核：缺平台导出表（上传 IP、制作机器码、加密锁号）"
        missing["B10"] = "缺平台导出表（保证金转出账户）"
    if not has_evaluation:
        missing["B5"] = "缺评标打分表"
    if not available.get("enterprise"):
        missing["B6"] = "缺企业登记信息（股东、实际控制人、地址、电话）：在检索平台接入检索源，或导入企业信息快照"
    missing["B7"] = "缺评审记录与约定材料：未提供约定材料时，不从中标结果或报价排序反推事先约定"
    if not available.get("history"):
        missing["B8"] = "缺历史投标记录：需导入各投标人的历史共同投标项目"

    rows: list[dict] = []
    seen: set[str] = set()
    for rule in MID.rules.values():
        if rule.category in seen:
            continue
        seen.add(rule.category)
        reason = missing.get(rule.category, "")
        rows.append(
            {
                "category": rule.category,
                "name": rule.category_name,
                "status": "未核" if reason else "已核",
                "missing": reason,
                "findings": hit_count.get(rule.category, 0),
                "statutory": any(r.statutory for r in MID.rules.values() if r.category == rule.category),
            }
        )
    rows.sort(key=lambda item: (len(item["category"]), item["category"]))
    return rows


UNRATED = "暂无法评级"
# 外部线索的来源：由引擎传入。拿文档比对已有的线索，返回外部事实转成的线索与它们的证据来源。
ExtraDrafts = Callable[[list["Draft"]], Awaitable[tuple[list["Draft"], dict[str, int]]]]


def _fact(draft: Draft) -> tuple[str, str, frozenset[str]]:
    """这条线索对应哪一项事实：类别、事实细类、涉及的投标人。"""
    return (draft.category, draft.fact_key or draft.rule_id, _parties(draft))


def _clusters(drafts: list[Draft]) -> list[dict]:
    """把线索连成关联组：甲与乙、乙与丙各有线索，三家算一组。

    围标是团伙行为，拆成两两一对分别评级，每一对都只剩一两条线索，看不出全貌。
    """
    parent: dict[str, str] = {}

    def find(name: str) -> str:
        while parent[name] != name:
            parent[name] = parent[parent[name]]  # 路径减半
            name = parent[name]
        return name

    parties_of: list[list[str]] = []
    appearance: dict[str, int] = {}  # 投标人第一次出现的先后，组内名单按这个顺序读起来才顺
    for draft in drafts:
        parties = sorted(_parties(draft)) or ["未标明投标人"]
        parties_of.append(parties)
        for name in [*dict.fromkeys(item.bidder_name for item in draft.evidence if item.bidder_name), *parties]:
            appearance.setdefault(name, len(appearance))  # 按证据里出现的先后记名次
        for name in parties:
            parent.setdefault(name, name)
        for other in parties[1:]:
            parent[find(parties[0])] = find(other)
    groups: dict[str, dict] = {}
    for name in parent:
        root = find(name)
        group = groups.setdefault(
            root,
            {
                "members": set(),
                "subject": set(),
                "behavior": set(),
                "statistics": set(),
                "statutory": False,
                "statutory_categories": set(),
            },
        )
        group["members"].add(name)
    for group in groups.values():
        group["members"] = sorted(group["members"], key=appearance.__getitem__)
    for draft, parties in zip(drafts, parties_of, strict=True):
        group = groups[find(parties[0])]
        rule = MID.rules.get(draft.rule_id)
        kind = rule.kind if rule else "behavior"
        # 法定“视为串通”要有实证支撑：规则包登记为 statutory + strong，
        # 而且这条线索本身确实被定到“重点核查”。
        # 只看规则不看实际等级会出事：B1-03（创建时间接近）在包里是 statutory，
        # 但代码里单一时间维度只给“一般关注”，评级时却仍按法定强证据算，
        # 结果“联系方式相同 + 时间接近 + 报价有规律”就能定到最高档。
        statutory = bool(rule and rule.statutory and draft.rule_strength == "strong" and draft.grade == "重点核查")
        # 纯统计筛查（报价接近度、离散度）只作提示：不并入行为线索，也不参与评级。
        # 它们看的是数字分布，不看标书内容；市场竞争充分时同样会出现，
        # 把它算进“独立事实”会让一份干净标书凭空长出一个等级。
        if draft.rule_id in STATISTICAL_RULES:
            group["statistics"].add(_fact(draft))
        else:
            group["subject" if kind == "subject" else "behavior"].add(_fact(draft))
        group["statutory"] = group["statutory"] or statutory
        if statutory and kind != "subject":
            group["statutory_categories"].add(draft.category)
    return list(groups.values())


# 有这么多项没核就不算完整分析。八项里只差一两项（例如只缺企业信息）仍算覆盖充分：
# 上传 IP、机器码、保证金账户、评标打分、历史记录这些“另配资料”本来就常有缺项。
INCOMPLETE_FROM = 3


def _scope_of(coverage: list[dict]) -> dict:
    """这一次分析覆盖了多大范围：几项已核、哪几项没核、算不算初步分析。"""
    analysed = [str(row.get("name") or row.get("category")) for row in coverage if row.get("status") == "已核"]
    missing = [str(row.get("name") or row.get("category")) for row in coverage if row.get("status") != "已核"]
    return {
        "level": "preliminary" if len(missing) >= INCOMPLETE_FROM else "complete",
        "analysed": len(analysed),
        "total": len(coverage),
        "analysed_names": analysed,
        "missing_names": missing,
    }


def _with_scope(rating: str, reason: str, scope: dict) -> str:
    """把覆盖范围写进评级理由。

    只说“已查范围内未发现线索”是不够的：读者会把“没查”当成“没问题”。
    没有线索时明确写出只覆盖了哪几项、哪几项没核，并说明这不等于项目没有问题；
    已经有线索的项目只补一句没核项，不冲淡结论。
    """
    analysed, missing = scope["analysed"], scope["missing_names"]
    if not missing:
        return reason
    if rating == "未发现异常":
        covered = "、".join(scope["analysed_names"]) or "投标文件可比对的部分"
        return (
            f"仅依据已上传的材料，{covered}这几项没有发现线索"
            f"（{analysed}/{scope['total']} 项已核）；"
            f"{'、'.join(missing)}因缺资料未核，本次结论只覆盖已核范围，不代表项目没有问题。"
        )
    return f"{reason}另有{'、'.join(missing)}因缺资料未核。"


def _rate(drafts: list[Draft], bidders: int, has_platform: bool = True) -> tuple[str, str]:
    """项目评级：按判定表，以关联组为单位数“独立事实”。

    - 重点核查：同一组投标人身上，主体关联 ≥1 项且行为线索 ≥2 项，且至少 1 项是法定“视为串通”的强证据；
      或者没有企业登记信息时，3 类以上的法定“视为串通”强证据并存（最高档不能取决于有没有导入企业信息）；
    - 疑似异常：同一组投标人身上多项独立事实并存；
    - 一般关注：只有 1 项事实；
    - 暂无法评级：只有一家投标文件，缺关键对照材料；
    - 未发现异常：已查范围内没有线索。

    “独立事实”按类别 + 事实细类 + 涉及投标人来数：同一事实的多处副本只算一条依据，
    同一规则下不同的关联事实（同一股东、同一电话、同一地址）各算一项。
    缺平台导出表不拒绝评级：已查范围内有什么就按什么评，缺的部分写进未核事项。
    """
    if bidders < 2:
        return UNRATED, "只有一家投标文件，不做跨主体判断，也不给项目评级。"
    if not drafts:
        reason = "已查范围内未发现围标串标线索。"
        if not has_platform:
            reason += "缺平台导出表，上传 IP、制作机器码、加密锁号未核。"
        return "未发现异常", reason

    groups = _clusters(drafts)
    best = max(groups, key=lambda item: (len(item["subject"]) + len(item["behavior"]), item["statutory"]))
    if not best["subject"] and not best["behavior"]:
        # 只有统计提示：说明“报价分布值得看一眼”，但不足以推断协同
        statistical = sum(len(group["statistics"]) for group in groups)
        if statistical:
            return (
                "一般关注",
                f"报价分布有 {statistical} 处值得核实的地方（前两名接近或离散度过低），"
                "但标书内容没有发现关联，不足以推断协同；先核对分项单价与成本构成。",
            )
    subject, behavior = len(best["subject"]), len(best["behavior"])
    members = list(best["members"])
    scope = "" if members == ["未标明投标人"] else f"，指向同一组投标人（{'、'.join(members)}）"
    statutory_kinds = len(best["statutory_categories"])
    if best["statutory"] and (subject >= 1 and behavior >= 2 or statutory_kinds >= 3):
        if subject:
            reason = f"主体关联 {subject} 项、行为线索 {behavior} 项并存{scope}，且含法定“视为串通”情形的强证据。"
        else:
            reason = f"{statutory_kinds} 类法定“视为串通”情形的强证据并存{scope}，投标文件出自同一方或经过协同。"
        return "重点核查", reason
    if subject + behavior >= 2:
        detail = f"主体关联 {subject} 项" if subject else ""
        detail += "、" if subject and behavior else ""
        detail += f"行为线索 {behavior} 项" if behavior else ""
        return "疑似异常", f"有 {subject + behavior} 项独立事实并存{scope}（{detail}），疑似协同，需逐项复核。"
    return "一般关注", f"只有 1 项事实（{'、'.join(members)}），不足以推断串通。"


def _needs_model(draft: Draft, policy: policy_module.Policy | None = None) -> bool:
    """按分析策略决定这条线索要不要送模型。

    - 默认（low_confidence_only 开）：弱信号（等级不到最高档）或需要排除公共素材的线索才送。
    - 关掉它：所有线索都送模型，由模型再判一次。
    - statutory_always 开：命中法定“视为串通”的强规则一律送（即使等级已经是最高档）。
    """
    active = policy or policy_module.DEFAULT
    if draft.origin == "external":
        return False  # 企业登记事实的“合理解释”是固定的，不逐条送模型；它参与项目级研判
    statutory = draft.rule_strength == "strong" and _is_statutory(draft.rule_id)
    if active.statutory_always and statutory:
        return True
    if not active.low_confidence_only:
        return True
    return draft.grade != "重点核查" or draft.rule_id in MODEL_REVIEW_RULES


def _is_statutory(rule_id: str) -> bool:
    """规则是否属于法定“视为串通”情形：读规则包里的 statutory 标记。"""
    rule = MID.rules.get(rule_id)
    return bool(rule and rule.statutory)


def _validate_citations(draft: Draft, result: pair_judge.PairJudgement) -> tuple[bool, str]:
    """每条模型引文都必须逐字来自它声明的证据；编号口径与 judge_pair 输入完全一致。"""
    citations = result.citations
    if not isinstance(citations, list) or not citations:
        return False, "模型未提供有效引文，模型结论已丢弃"
    evidence = draft.evidence[:4]
    for position, citation in enumerate(citations, start=1):
        if not isinstance(citation, dict):
            return False, f"第 {position} 条模型引文格式无效，模型结论已丢弃"
        evidence_index = citation.get("evidence_index")
        if type(evidence_index) is not int or not 1 <= evidence_index <= len(evidence):
            return False, f"第 {position} 条模型引文的证据编号无效，模型结论已丢弃"
        quote = citation.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            return False, f"第 {position} 条模型引文为空，模型结论已丢弃"
        if not verify_quote(quote, evidence[evidence_index - 1].quote):
            return False, f"第 {position} 条模型引文未逐字匹配证据 {evidence_index}，模型结论已丢弃"
    return True, f"{len(citations)} 条模型引文均逐字匹配指定证据"


def _fuse(draft: Draft, result: pair_judge.PairJudgement | None) -> None:
    """融合：规则结论与模型结论合成最终等级。模型只回答“是否另有合理解释”，不把线索抬到最高档。"""
    if result is None:
        draft.other_explanations = f"{draft.other_explanations} 未经模型研判，以上为规则结论。"
        draft.fusion_decision = "规则结论（未经模型研判）"
        return
    if not result.ok:
        draft.other_explanations = f"{draft.other_explanations} 模型研判失败（{result.error}），以上为规则结论。"
        draft.fusion_decision = "规则结论（模型调用失败）"
        return
    citation_passed, citation_note = _validate_citations(draft, result)
    draft.citation_passed = citation_passed
    draft.citation_note = citation_note
    if not citation_passed:
        # 不设置任何模型意见字段，也绝不调用 fuse_pair：篡改引文不能触发升级或降级。
        draft.fusion_decision = "规则结论（引文未逐字校验，模型结论丢弃）"
        return
    draft.judged_by = "rule+model"
    draft.model_grade = result.stance
    draft.model_confidence = result.confidence
    draft.model_reason = result.reason
    # 融合决策只有一份：fusion.fuse_pair（规则等级 × 模型态度 × 置信度 → 最终等级）
    outcome = fusion.fuse_pair(
        rule_grade=draft.grade,
        stance=result.stance,
        confidence=result.confidence,
        model_reason=result.reason,
        current_reason=draft.reason,
        current_confidence=draft.confidence,
    )
    draft.grade = outcome.grade
    draft.fusion_decision = outcome.decision
    draft.reason = outcome.reason
    draft.confidence = outcome.confidence
    if result.other and result.other != "无":
        draft.other_explanations = result.other
    if result.suggestion:
        draft.suggestion = result.suggestion


async def _review_with_model(
    drafts: list[Draft],
    provider: dict | None,
    recorder: Recorder,
    policy: policy_module.Policy | None = None,
    temperature: float | None = None,
    tools: ToolRunner | None = None,
) -> tuple[dict[int, pair_judge.PairJudgement], dict, str | None]:
    """对需要研判的线索并发调用模型。返回按线索序号的结果、过程明细、未参与时的原因。

    送哪些、送几条、温度多少都来自分析策略；没有策略时用与接入前一致的默认值。
    """
    active = policy or policy_module.DEFAULT
    limit = active.max_per_run or MAX_MODEL_REVIEW
    step = await recorder.start("judge", "智能研判")
    candidates = [(index, draft) for index, draft in enumerate(drafts) if _needs_model(draft, active)]
    capped = max(0, len(candidates) - limit)
    candidates = candidates[:limit]
    if not provider:
        await recorder.finish(step, {"说明": "未配置模型网关，本次只执行规则比对"}, status="skipped")
        return {}, {"说明": "未配置模型网关，本次只执行规则比对"}, "未配置模型网关"
    if not candidates:
        await recorder.finish(step, {"说明": "没有需要研判的线索"}, status="skipped")
        return {}, {"说明": "没有需要研判的线索"}, None
    model = (provider.get("models") or [{}])[0]
    model_name = model.get("remote_name") or model.get("id")
    semaphore = asyncio.Semaphore(JUDGE_CONCURRENCY)
    failures = 0
    paused = 0
    results: dict[int, pair_judge.PairJudgement] = {}

    async def one(index: int, draft: Draft) -> None:
        nonlocal failures, paused
        if failures >= MAX_FAILURES:
            return
        async with semaphore:
            await recorder.check()  # 用户取消时不再发起新的调用
            result = await pair_judge.judge_pair(draft, provider, model_name, temperature=temperature)
        failures = 0 if result.ok else failures + 1
        paused += 1 if getattr(result, "paused", False) else 0
        results[index] = result

    # 预算、缓存、暂停调用、限流与事件留痕都在这一次运行的上下文里生效；
    # 只读工具（检索已发布的法规、取招标文件条款上下文）也挂在这里，模型研判时可以查依据、对照模板
    with client.run_context(events=getattr(recorder, "event", None), tools=tools):
        await asyncio.gather(*(one(index, draft) for index, draft in candidates))
    # 逐次调用留痕：只记线索标题、模型结论、耗时、是否失败与原因；不记原文全文、密钥与完整报文
    calls = [
        {
            "线索": drafts[index].title[:30],
            "模型结论": result.stance or "—",
            "置信度": round(result.confidence, 2),
            "耗时毫秒": result.latency_ms,
            "失败": not result.ok,
            "失败原因": result.error or "",
        }
        for index, result in sorted(results.items())
    ]
    failed = sum(1 for result in results.values() if not result.ok)
    detail = {
        "模型": model_name,
        "并发": JUDGE_CONCURRENCY,
        "应研判": len(candidates) + capped,
        "已研判": len(results),
        "未研判": len(candidates) - len(results),
        "超上限只出规则结论": capped,
        "策略": {
            "只送不确定的线索": active.low_confidence_only,
            "法定情形一律复核": active.statutory_always,
            "单次上限": limit,
            "温度": active.temperature if temperature is None else temperature,
        },
        "失败": failed,
        "暂停调用": paused,
        "平均耗时毫秒": round(sum(r.latency_ms for r in results.values()) / max(1, len(results))),
        "调用明细条数": len(calls),
        "调用明细": calls,
    }
    await recorder.finish(step, detail, status="done" if results and failed < len(results) else "failed")
    reason = None
    if not results:
        reason = "模型连续失败后被停用，本次只执行规则比对"
    elif failed == len(results):
        reason = "模型调用全部失败，本次只执行规则比对"
    elif capped:
        reason = f"有 {capped} 条线索超出单次研判上限，只给了规则结论"
    return results, detail, reason


async def inspect_mid(
    bids: list[Loaded],
    tender: list[Loaded],
    platform: list[Loaded],
    recorder: Recorder,
    provider: dict | None = None,
    evaluation: list[Loaded] | None = None,
    policy: policy_module.Policy | None = None,
    temperature: float | None = None,
    extra_drafts: ExtraDrafts | None = None,
    external: dict[str, bool] | None = None,
    tools: ToolRunner | None = None,
    rule_state: dict[str, dict] | None = None,
) -> tuple[list[Draft], dict]:
    step = await recorder.start("parse", "解析投标文件")
    parse_targets = [doc for doc in [*bids, *tender, *platform] if doc.role != "platform"]
    parse_sem = asyncio.Semaphore(3)

    async def parse_one(doc: Loaded) -> None:
        async with parse_sem:
            await recorder.check()
            try:
                doc.parsed = await asyncio.to_thread(parse, doc.path)
            except Exception as exc:  # noqa: BLE001 - 单份失败不影响其余文件
                doc.error = f"{type(exc).__name__}: {exc}"[:200]

    await asyncio.gather(*(parse_one(doc) for doc in parse_targets))
    ok = [doc for doc in bids if doc.parsed is not None]
    await recorder.finish(
        step,
        {
            "投标文件": len(bids),
            "解析成功": len(ok),
            "失败": [{"文件": doc.file_name, "原因": doc.error} for doc in bids if doc.error],
            "页数": sum(doc.parsed.page_count for doc in ok),
        },
        status="done" if ok else "failed",
    )
    if not ok:
        return [], {"error": "投标文件全部解析失败", "rating": "暂无法评级", "rating_reason": "没有可用的投标文件。"}

    step = await recorder.start("extract", "提取文档属性、联系人与文本特征")
    template: set[str] = set()
    for doc in tender:
        if doc.parsed is not None:
            units = split_units(doc.parsed, min_length=8)
            template.update(_norm(unit.text) for unit in units)
            if tools is not None:
                # 模型判断“是不是照录招标文件”时，可以取招标文件的条款原文对照
                tools.clauses.extend(Clause(doc.file_name, unit.page_no, unit.text) for unit in units)

    template_images: set[str] = set()
    for doc in tender:
        if doc.parsed is not None:
            template_images.update(image_hashes(doc.path))

    files: list[BidFile] = []
    for doc in ok:
        units = split_units(doc.parsed, min_length=4)  # 联系人等短句也要保留，否则证据找不到原文
        text = "\n".join(block.text for block in doc.parsed.blocks)  # 短句也要看，不能只取条款
        phones, emails, ids, names = _contacts(text)
        grams = [
            (u, _grams(u.text))
            for u in units
            if len(_norm(u.text)) >= MIN_SIMILAR_LENGTH and _norm(u.text) not in template
        ]
        files.append(BidFile(doc, units, grams, phones, emails, ids, names, text, image_hashes(doc.path)))
    await recorder.finish(
        step,
        {
            "投标人": len({f.doc.bidder_id for f in files}),
            "可比对段落": sum(len(f.grams) for f in files),
            "模板段落（已排除）": len(template),
            "图片": sum(len(f.images) for f in files),
            "电话": sum(len(f.phones) for f in files),
            "邮箱": sum(len(f.emails) for f in files),
        },
    )

    step = await recorder.start("compare", "多维比对")
    drafts: list[Draft] = []
    # 只在不同投标人之间比对：一家多份文件（技术标/商务标/报价文件）不能互相比，
    # 否则会报出"甲公司与自己联系方式相同"这类假阳性。文件对内部仍全部参与比对。
    compared_pairs = 0
    for a, b in combinations(files, 2):
        if _bidder_key(a) == _bidder_key(b):
            continue
        compared_pairs += 1
        await recorder.check()
        drafts.extend(_compare_metadata(a, b))
        drafts.extend(_compare_contacts(a, b))
        similarity = _compare_text(a, b, template)
        if similarity is not None:
            drafts.append(similarity)
        mixing = _compare_mixing(a, b)
        if mixing is not None:
            drafts.append(mixing)
        images = _compare_images(a, b, template_images)
        if images is not None:
            drafts.append(images)
    rows: list[dict[str, str]] = []
    for doc in platform:
        try:
            rows.extend(_read_platform(doc.path, document_id=doc.document_id, file_name=doc.file_name))
        except Exception as exc:  # noqa: BLE001
            doc.error = f"{type(exc).__name__}: {exc}"[:200]
    drafts.extend(_analyse_platform(rows, files))
    await recorder.finish(step, {"两两比对": compared_pairs, "线索": len(drafts)})

    # 评标打分表：识别专家打分离群与合计算错。没有评标资料时记入未核事项。
    step = await recorder.start("scoring", "分析评标打分表")
    scoring_notes: list[str] = []
    evaluation = evaluation or []
    if evaluation:
        tables = []
        for doc in evaluation:
            await recorder.check()
            try:
                tables.extend(scoring.read_score_tables(doc.path))
            except Exception as exc:  # noqa: BLE001 - 单份打分表读不出不影响其余
                doc.error = f"{type(exc).__name__}: {exc}"[:200]  # 引擎据此把这份材料标成“解析失败”
                scoring_notes.append(f"评标资料解析失败：{doc.file_name}（{type(exc).__name__}）")
        score_findings = scoring.analyse(tables, {f.doc.bidder_id or "": f.doc.bidder_id or "" for f in files})
        for item in score_findings:
            drafts.append(
                Draft(
                    rule_id="B5-01" if item.kind == "expert_outlier" else "B5-02",
                    category="B5",
                    category_name=(MID.rules["B5-01"].category_name if item.kind == "expert_outlier" else MID.rules["B5-02"].category_name),
                    title=item.title,
                    grade=item.grade,
                    # 依据取规则包里的那一条，改规则包即可，这里不另写一份
                    basis=(MID.rules["B5-01"].basis if item.kind == "expert_outlier" else MID.rules["B5-02"].basis),
                    reason=item.reason,
                    fact=item.fact,
                    evidence=[
                        Evidence(
                            document_id=evaluation[0].document_id,
                            file_name=evaluation[0].file_name,
                            bidder_id=None,
                            bidder_name=None,
                            page_no=0,
                            bbox=None,
                            quote=f"{label}：{text}",
                        )
                        for label, text in item.evidence
                    ],
                    suggestion=item.suggestion,
                    confidence=0.7 if item.grade == "疑似异常" else 0.55,
                    other_explanations="评分尺度宽严不同也可能造成偏离；单次偏离不足以认定串通，需结合利益关系核实。",
                    rule_strength="weak",
                )
            )
        await recorder.finish(
            step,
            {"打分表": len(tables), "评分异常": len(score_findings)},
            status="done",
        )
    else:
        scoring_notes.append("缺评标打分表：专家打分离群、客观项口径未核。")
        await recorder.finish(step, {"打分表": 0, "说明": "没有上传评标资料"}, status="skipped")

    # 企业关联与历史共同投标：实体服务读外部事实，这里把它的答案并成线索，一起研判、一起评级。
    # 读不到（没有外部事实、检索源没配）不算失败：这一类在覆盖表里如实记成“未核”。
    external_sources: dict[str, int] = {}
    external_count = 0
    if extra_drafts is not None:
        step = await recorder.start("entities", "企业关联与历史投标")
        more: list[Draft] = []
        try:
            more, external_sources = await extra_drafts(drafts)
        except Exception as exc:  # noqa: BLE001 - 外部事实读不出来，不让已经比对出的线索跟着丢
            log.warning("读取企业关联失败：%s: %s", type(exc).__name__, str(exc)[:160])
        drafts.extend(more)
        external_count = len(more)
        await recorder.finish(
            step,
            {
                "企业关联": sum(1 for draft in more if draft.fact_key != "co_bid"),
                "历史共同投标": sum(1 for draft in more if draft.fact_key == "co_bid"),
                "说明": "" if more else "外部事实里没有查出投标人之间的关联",
            },
            status="done",
        )

    # 规则库里的启停与强度：停用的规则不出线索，强度以规则库为准（评级与模型意见都看这个强度）
    drafts, applied = rule_state_module.apply_mid(drafts, rule_state_module.load(rule_state))
    adjusted = rule_state_module.note(applied)

    results, _judge_detail, mode_reason = await _review_with_model(
        drafts, provider, recorder, policy, temperature, tools
    )
    for index, draft in enumerate(drafts):
        _fuse(draft, results.get(index))

    step = await recorder.start("rate", "项目评级")
    bidders = len({f.doc.bidder_id for f in files})
    rating, rating_reason = _rate(drafts, bidders, bool(rows))
    # 九类特征的覆盖状态：已核 / 未核（含缺什么资料）。这条数据是标中分析的“家底”，
    # 界面据此显示“本项未核”，不用一句“已检查完毕”掩盖缺失。
    coverage = _coverage(drafts, bool(rows), bool(evaluation), tender, external or {})
    # 这一次查了多大范围：几项已核、哪几项没核。结论要说清覆盖范围——
    # 只传投标文件也能出初步结论，但必须让人知道上传 IP、机器码、保证金账户这些没看到。
    scope = _scope_of(coverage)
    rating_reason = _with_scope(rating, rating_reason, scope)
    notes = [row["missing"] for row in coverage if row["status"] == "未核"]
    if not tender:
        notes.insert(0, "缺招标资料：无法排除强制照录的模板内容，文本相似度可能偏高。")
    notes.extend(scoring_notes)
    if adjusted:
        notes.append(adjusted)
    await recorder.finish(step, {"项目等级": rating, "理由": rating_reason, "未核事项": notes})

    grades: dict[str, int] = {}
    for draft in drafts:
        grades[draft.grade] = grades.get(draft.grade, 0) + 1
    judged = sum(1 for draft in drafts if draft.judged_by == "rule+model")
    summary = {
        "coverage": coverage,
        "mode": "rule+model" if judged else "rule",
        "mode_reason": mode_reason,
        "judged": judged,
        "bidders": bidders,
        "files": len(bids),
        "parsed": len(ok),
        "findings": len(drafts),
        "grades": grades,
        "rating": rating,
        "rating_reason": rating_reason,
        # 分析范围：level=complete 表示八项都核过（或只差不影响结论的项），
        # preliminary 表示有特征因缺资料没核，界面上标“初步分析”并列出未核项
        "scope": scope,
        "notes": notes,
        # 外部事实来的线索数，以及它们的证据来源（输出前自查要认得这些来源）
        "external": {"findings": external_count, "enterprise": bool((external or {}).get("enterprise")),
                     "history": bool((external or {}).get("history"))},
        "evidence_sources": external_sources,
        # 这一次按规则库做了哪些调整（停用、调强度），报告与全链路里如实带出
        "rule_state": applied,
    }
    # 评级之后：为每家投标人生成 3 条人工核验任务（单位负责人、股东或最终受益人、历史共同参投），
    # 官方入口只给链接，由人登录核验并留存证据；同一项目重复运行不重复生成。
    # 运行编号取自记录器（Recorder 没有公开的访问器，测试用的假记录器没有这个属性）。
    summary["verification_tasks"] = await registry.ensure_verification_tasks(getattr(recorder, "_run_id", None))
    return drafts, summary
