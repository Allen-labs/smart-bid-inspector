"""审查引擎的测试：规则、引文校验、条款切分、标前主链路、标中比对与评级。"""

from __future__ import annotations

from pathlib import Path

from docx import Document as Docx

from app.inspection import mid, pre
from app.inspection.common import Draft, Loaded
from app.inspection.judge import _verify_quote
from app.inspection.rules import load_pre_rules, match
from app.inspection.units import split_units
from app.schemas.document import Block, DocMetadata, ParsedDocument


class _Recorder:
    """测试用的过程记录器：只记步骤，不碰数据库。"""
    async def check(self):
        pass

    async def abort(self, note):
        pass

    def __init__(self) -> None:
        self.steps: list[tuple[str, str, str]] = []

    async def start(self, key: str, name: str) -> int:
        self.steps.append((key, name, "running"))
        return len(self.steps)

    async def finish(self, step_id: int, detail=None, status: str = "done") -> None:
        key, name, _ = self.steps[step_id - 1]
        self.steps[step_id - 1] = (key, name, status)


def test_rules_hit_planted_clauses_and_miss_neutral_ones():
    rules = load_pre_rules()
    assert [hit.rule.id for hit in match("投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构。", rules)] == [
        "A1-01"
    ]
    assert [hit.rule.id for hit in match("投标人注册资本不少于 5000 万元人民币。", rules)] == ["A3-01"]
    assert [hit.rule.id for hit in match("本项目采用综合评分法，满分 100 分，其中价格分 8 分。", rules)] == ["A6-05"]
    # 价格分 30 分不低于法定下限，不应报
    assert match("评标办法：技术部分 40 分、商务部分 20 分、价格部分 30 分、信誉部分 10 分。", rules) == []
    for neutral in (
        "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
        "中标人应在项目所在地设立售后服务点，接到报修后 4 小时内到场。",
        "投标人须提供项目负责人近 6 个月的社保证明。",
    ):
        assert match(neutral, rules) == [], neutral


def test_quote_must_be_verbatim():
    text = "投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构。"
    assert _verify_quote("须在上海市浦东新区注册成立", text)
    assert _verify_quote("须在上海市 浦东新区 注册成立", text)  # 空白差异不算
    assert not _verify_quote("须在上海市浦东新区登记", text)  # 原文里没有“登记”
    assert not _verify_quote("", text)


def test_units_drop_table_of_contents_and_page_numbers():
    doc = ParsedDocument(
        path="x",
        mime="text/plain",
        page_count=1,
        blocks=[
            Block(page_no=1, text="投标人须知前附表........................ 3"),
            Block(page_no=1, text="第 12 页"),
            Block(page_no=1, text="投标人须具有独立承担民事责任的能力。"),
            Block(page_no=1, kind="table", text="", table=[["资格条件", "营业执照"], ["", ""]]),
        ],
    )
    texts = [unit.text for unit in split_units(doc)]
    assert "投标人须具有独立承担民事责任的能力。" in texts
    assert "资格条件 营业执照" in texts
    assert not any("...." in text or text == "第 12 页" for text in texts)


async def test_pre_stage_rule_only_path(tmp_path: Path):
    path = tmp_path / "tender.docx"
    doc = Docx()
    doc.add_paragraph("投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构。")
    doc.add_paragraph("投标人须具有独立承担民事责任的能力。")
    doc.save(str(path))

    loaded = Loaded(document_id="d1", file_name="tender.docx", title="招标文件", role="tender", path=path)
    recorder = _Recorder()
    drafts, summary = await pre.inspect_pre([loaded], recorder, None)

    assert summary["mode"] == "rule"
    assert summary["rating"] == "重点关注"
    assert [draft.rule_id for draft in drafts] == ["A1-01"]
    assert drafts[0].judged_by == "rule"
    assert "未配置模型网关" in drafts[0].other_explanations
    assert drafts[0].evidence[0].page_no == 1
    assert recorder.steps[0][2] == "done"


def _bid(name: str, author: str, company: str, text: str) -> mid.BidFile:
    parsed = ParsedDocument(
        path=f"{name}.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        page_count=1,
        has_coordinates=False,
        blocks=[Block(page_no=1, text=text)],
        metadata=DocMetadata(author=author, company=company, created="2026-01-10T09:12:00Z"),
    )
    doc = Loaded(
        document_id=name,
        file_name=f"{name}.docx",
        title="技术标",
        role="bid",
        path=Path(f"{name}.docx"),
        bidder_name=name,
    )
    doc.parsed = parsed
    units = split_units(parsed, min_length=4)
    phones, emails, ids, names = mid._contacts(text)
    grams = [(u, mid._grams(u.text)) for u in units if len(mid._norm(u.text)) >= mid.MIN_SIMILAR_LENGTH]
    return mid.BidFile(doc, units, grams, phones, emails, ids, names, text)


def test_mid_metadata_contacts_and_mixing():
    a = _bid("甲公司", "张工", "甲公司", "联系人：张某；联系电话：13800138000。本方案由我司独立编制，内容详实。")
    b = _bid(
        "乙公司",
        "张工",
        "甲公司",
        "联系人：张某；联系电话：13800138000。本方案由我司独立编制，内容详实。原编制单位：甲公司。",
    )
    c = _bid("丙公司", "李工", "丙公司", "联系人：李某；联系电话：13900139000。完全不同的施工组织安排与工期计划。")
    c.doc.parsed.metadata.created = "2026-01-08T15:20:00Z"  # 丙的创建时间与甲乙不重合

    meta = mid._compare_metadata(a, b)
    assert {draft.rule_id for draft in meta} == {"B1-01", "B1-02", "B1-03"}  # 作者、公司、创建时间三项都一致
    assert all(draft.grade == "重点核查" for draft in meta)  # 两个维度一致
    assert mid._compare_metadata(a, c) == []

    contacts = mid._compare_contacts(a, b)
    assert {draft.rule_id for draft in contacts} == {"B2-02", "B2-03"}
    # 证据必须是原文摘录，页码来自解析层，不是合成标签
    assert "13800138000" in contacts[1].evidence[0].quote
    assert contacts[1].evidence[0].page_no == 1
    assert mid._compare_contacts(a, c) == []

    mixing = mid._compare_mixing(b, a)
    assert mixing is not None and mixing.rule_id == "B4-01"
    assert mid._compare_mixing(a, c) is None


def test_rating_follows_the_decision_table():
    weak = [Draft("B1-07", "B1", "同人编制", "上传 IP 相同", "一般关注", "", "")]
    # 强证据：规则包里登记为法定情形，而且规则库里这条规则的强度是“强”
    strong = [
        Draft("B1-01", "B1", "同人编制", "作者相同", "重点核查", "", "", rule_strength="strong"),
        Draft("B2-03", "B2", "联系人一致", "电话相同", "重点核查", "", "", rule_strength="strong"),
        Draft("B3-01", "B3", "文件异常一致", "文本相似", "重点核查", "", "", rule_strength="strong"),
    ]
    # 没有主体关联（没导入企业登记信息），法定强证据只有两类，另有一条弱信号：够不上最高档
    two_kinds = strong[:1] + strong[2:] + [Draft("B1-07", "B1", "同人编制", "上传 IP 相同", "一般关注", "", "")]
    assert mid._rate([], 3, True)[0] == "未发现异常"
    assert mid._rate([], 3, False)[0] == "未发现异常"  # 缺平台数据也在已查范围内给结论，未核的部分另记
    assert mid._rate(weak, 3, True)[0] == "一般关注"  # 只有一条弱线索
    assert mid._rate(strong, 3, True)[0] == "重点核查"  # 三类法定“视为串通”的强证据并存，不依赖有没有企业登记信息
    assert mid._rate(two_kinds, 3, True)[0] == "疑似异常"  # 两类法定强证据加一条弱信号，只是多项事实并存
    assert mid._rate(strong, 1, True)[0] == "暂无法评级"  # 只有一家


def test_arithmetic_price_check_ignores_near_equal_gaps(tmp_path: Path):
    """报价差额不相等时不能报“等差”。

    这条曾经误报过：486 万的项目用“平均价 0.5%”作容差（2.4 万），
    差额 6.5 万与 5.3 万相差 1.2 万也被判成等差。真实采购里这是两档完全不同的让价。
    """
    from openpyxl import Workbook

    def build(prices: list[tuple[str, int]]) -> list[dict]:
        book = Workbook()
        sheet = book.active
        sheet.append(["投标人", "投标报价（元）", "上传IP"])
        for name, price in prices:
            sheet.append([name, price, f"10.0.0.{len(name)}"])
        path = tmp_path / f"opening-{prices[0][1]}.xlsx"
        book.save(str(path))
        return mid._read_platform(path)

    # 差额 65,000 与 53,000：不相等，不应报
    uneven = mid._analyse_platform(build([("甲公司", 4520000), ("乙公司", 4680000), ("丙公司", 4745000)]), [])
    assert "B3-06" not in {draft.rule_id for draft in uneven}

    # 差额 120,000 与 120,000：真正等差，应报
    even = mid._analyse_platform(build([("甲公司", 12060000), ("乙公司", 12072000), ("丙公司", 12084000)]), [])
    assert "B3-06" in {draft.rule_id for draft in even}


def test_platform_table_detects_machine_code_and_deposit_account(tmp_path: Path):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(["投标人", "投标报价（元）", "上传IP", "制作机器码", "保证金转出账户"])
    sheet.append(["甲公司", 9865000, "10.20.30.41", "MACHINE-01", "6222-0001"])
    sheet.append(["乙公司", 9890000, "10.20.30.41", "MACHINE-01", "6222-0001"])
    sheet.append(["丙公司", 9915000, "10.20.31.77", "MACHINE-02", "6222-0009"])
    path = tmp_path / "opening.xlsx"
    book.save(str(path))

    rows = mid._read_platform(path)
    assert len(rows) == 3 and rows[0]["投标人"] == "甲公司"

    drafts = mid._analyse_platform(rows, [])
    rules = {draft.rule_id for draft in drafts}
    assert {"B1-06", "B10-01", "B1-07", "B3-06"} <= rules
    machine = next(draft for draft in drafts if draft.rule_id == "B1-06")
    assert machine.grade == "重点核查"
    assert {item.bidder_name for item in machine.evidence} == {"甲公司", "乙公司"}


def test_identical_images_across_bidders_are_reported(tmp_path: Path):
    """两家投标文件里放同一张图（内容相同、文件名不同），应当报出；不同图不报。"""
    import pymupdf
    from docx import Document as Docx
    from docx.shared import Inches

    def picture(path: Path, seed: int) -> None:
        doc = pymupdf.open()
        page = doc.new_page(width=200, height=200)
        # 8×8 的黑白格子：对比足够强，缩到 8×8 后仍能区分
        for row in range(8):
            for col in range(8):
                dark = (row + col + seed) % 2 == 0
                page.draw_rect(
                    pymupdf.Rect(col * 25, row * 25, col * 25 + 25, row * 25 + 25),
                    color=(0, 0, 0),
                    fill=(0, 0, 0) if dark else (1, 1, 1),
                )
        pix = page.get_pixmap()
        doc.close()
        image = tmp_path / f"{path.stem}.png"
        pix.save(str(image))
        word = Docx()
        word.add_picture(str(image), width=Inches(2))
        word.save(str(path))

    a, b, c = tmp_path / "a.docx", tmp_path / "b.docx", tmp_path / "c.docx"
    picture(a, 3)
    picture(b, 3)
    picture(c, 4)  # 奇偶不同，格子图案相反

    ha, hb, hc = mid.image_hashes(a), mid.image_hashes(b), mid.image_hashes(c)
    assert ha and ha == hb and ha != hc

    def bid(path: Path, name: str) -> mid.BidFile:
        parsed = ParsedDocument(
            path=str(path), mime="x", page_count=1, blocks=[Block(page_no=1, text="技术方案正文内容各不相同。")]
        )
        doc = Loaded(document_id=name, file_name=path.name, title="技术标", role="bid", path=path, bidder_name=name)
        doc.parsed = parsed
        units = split_units(parsed, min_length=4)
        return mid.BidFile(
            doc, units, [], set(), set(), set(), set(), "技术方案正文内容各不相同。", mid.image_hashes(path)
        )

    finding = mid._compare_images(bid(a, "甲公司"), bid(b, "乙公司"), set())
    assert finding is not None and finding.rule_id == "B3-04"
    assert mid._compare_images(bid(a, "甲公司"), bid(c, "丙公司"), set()) is None
    # 招标文件模板里出现过的图要排除
    assert mid._compare_images(bid(a, "甲公司"), bid(b, "乙公司"), set(ha)) is None
