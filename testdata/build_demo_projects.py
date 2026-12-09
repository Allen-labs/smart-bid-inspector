"""构造四组代表性的演示项目，覆盖系统能给出的四种典型结论。

每个项目都是完整的一套：招标文件、投标文件、开标一览表、评标打分表，
需要外部企业数据的项目再带一份企业信息快照。素材全部是虚构企业，
正文按行业真实写法组织，目的是让分析结果可解释、可复核，而不是"看着像"。

四组项目分别验证：

1. 路灯养护（强串标）：文档属性、制作机器码、保证金账户、上传地址、正文相似全部命中，
   属于法定"视为串通"情形，结论应为重点核查；招标文件里另埋了排他性条款，同时验证体检。
2. 办公终端采购（隐形关联）：文件层面干净，单独看每份都正常；
   但两家股东相同、联系电话相同，另一家与其中一家同址——只有实体关系图能连起来。
3. 园区物业（陪标报价）：四家报价严格等差、上传地址完全相同，但制作设备与作者各不相同，
   属于单一信号，结论应为疑似异常而不是重点核查。
4. 校舍维修（干净对照）：四家独立编制，只有照录招标文件的公共条款相似，
   验证系统能把"应然相似"排除掉，不制造假阳性。

用法：python testdata/build_demo_projects.py
输出：testdata/demo/<slug>/ 下的全部素材 + project.yaml（清单与预期结论）
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import yaml
from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
OUT = HERE / "demo"

# ---------------------------------------------------------------- 通用工具


def write_docx(path: Path, title: str, sections: list[tuple[str, list[str]]], *, subtitle: str = "") -> None:
    """写一份排版规整的 Word：标题居中、正文小四、行距 1.5，便于阅读器里看。"""
    doc = Docx()
    normal = doc.styles["Normal"]
    normal.font.name = "微软雅黑"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.line_spacing = 1.5
    heading = doc.add_heading(title, level=0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if subtitle:
        line = doc.add_paragraph(subtitle)
        line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for section, paragraphs in sections:
        doc.add_heading(section, level=1)
        for paragraph in paragraphs:
            doc.add_paragraph(paragraph)
    doc.save(str(path))


def patch_docx(
    path: Path,
    *,
    author: str,
    last_modified_by: str,
    company: str,
    created: str,
    modified: str,
    rsids: list[str],
) -> None:
    """改写文档属性与编辑会话标识——"同人编制"靠的就是这些信号。"""
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "docProps/core.xml":
                xml = data.decode("utf-8")
                for tag, value in (("dc:creator", author), ("cp:lastModifiedBy", last_modified_by)):
                    xml = xml.replace(f"<{tag}/>", f"<{tag}>{value}</{tag}>")
                    if f"<{tag}>" in xml:
                        import re

                        xml = re.sub(rf"<{tag}>.*?</{tag}>", f"<{tag}>{value}</{tag}>", xml, flags=re.S)
                    else:
                        xml = xml.replace("</cp:coreProperties>", f"<{tag}>{value}</{tag}></cp:coreProperties>")
                import re

                for tag, value in (("dcterms:created", created), ("dcterms:modified", modified)):
                    if f"<{tag}" in xml:
                        xml = re.sub(rf"(<{tag}[^>]*>).*?(</{tag}>)", rf"\g<1>{value}\g<2>", xml, flags=re.S)
                data = xml.encode("utf-8")
            elif item.filename == "docProps/app.xml":
                xml = data.decode("utf-8")
                if "<Company>" in xml:
                    import re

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


def write_platform(path: Path, rows: list[dict], *, sheet_title: str = "开标一览表") -> None:
    """开标一览表：列名照交易平台的真实导出写，领域包的列名映射认得出这些列。"""
    book = Workbook()
    sheet = book.active
    sheet.title = sheet_title
    header = [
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
    sheet.append(header)
    for row in rows:
        sheet.append(
            [
                row["name"],
                row["credit"],
                row["price"],
                row["ip"],
                row["machine"],
                row["create"],
                row["lock"],
                row["account"],
                row["uploaded"],
            ]
        )
    widths = [30, 22, 16, 16, 20, 18, 16, 26, 22]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    book.save(str(path))


def write_scores(path: Path, rows: list[dict], *, title: str) -> None:
    """评标打分表：技术、商务、价格、信誉四项，合计与排序。"""
    book = Workbook()
    sheet = book.active
    sheet.title = "评分汇总"
    sheet.append([f"{title} 评标打分表"])
    sheet.append(["投标人", "技术分", "商务分", "价格分", "信誉分", "合计", "排名"])
    for row in rows:
        sheet.append([row["name"], row["tech"], row["biz"], row["price"], row["credit"], row["total"], row["rank"]])
    for index, width in enumerate([30, 10, 10, 10, 10, 10, 8], start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    book.save(str(path))


def write_snapshot(path: Path, rows: list[dict]) -> None:
    """企业信息快照：一行一家，含股东、实控人、地址、电话、历史共同投标。"""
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
    ]
    lines = [",".join(header)]
    for row in rows:
        lines.append(",".join(str(row[key]) for key in header))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


# ---------------------------------------------------------------- 行业正文素材

LIGHTING_OWN = [
    "本项目为城市道路照明设施日常养护，养护范围包括路灯 3,860 盏、箱式变电站 42 座、地下电缆 68 公里。",
    "养护内容分为日常巡检、故障修复、灯容灯貌整治、设施防盗与应急抢修五类，按月度考核。",
    "日常巡检每周不少于两次，主干道采用夜间巡查，支路采用日间巡查，巡检记录须有定位与时间戳。",
    "单灯故障自接到报修起 4 小时内到场，24 小时内修复；因电缆故障无法当日修复的，须设置临时照明。",
    "箱式变电站每季度进行一次预防性试验，试验项目包括绝缘电阻、接地电阻与保护装置动作特性。",
    "地下电缆每年进行一次全线探测，发现绝缘老化、外破隐患的区段列入年度整改计划。",
    "灯容灯貌整治每半年一次，包括灯杆清洗、灯具除尘、锈蚀部位除锈刷漆与标识牌更换。",
    "设施防盗采取人防与技防结合，重点区段加装电缆防盗报警装置，报警响应时间不超过 30 分钟。",
    "应急抢修实行 24 小时值班，接到大面积熄灯报告后 30 分钟内出动，2 小时内恢复主要道路照明。",
    "养护作业须遵守《城市道路照明工程施工及验收规程》CJJ 89 与《城市照明管理规定》。",
    "高空作业车操作人员须持特种作业操作证，作业前检查支腿、液压与限位装置，作业区设置围挡。",
    "占道作业须提前办理占道审批，夜间作业设置反光锥与警示灯，作业完毕及时清理现场。",
    "备品备件按上年度消耗量的 1.2 倍储备，LED 灯头、驱动电源、电缆接头为常备件。",
    "建立设施台账，一灯一档，记录安装日期、型号、光源功率、维修历史与更换记录。",
    "每月 5 日前提交上月养护月报，内容包括巡检完成率、故障修复及时率、材料消耗与下月计划。",
    "季度考核由甲方组织，考核内容包括亮灯率、设施完好率、投诉处理与资料完整性。",
    "亮灯率考核标准为不低于 98%，设施完好率不低于 97%，考核不达标的按合同扣减养护款。",
    "合同期内因养护不到位造成的设施损坏，由养护单位负责修复并承担相应责任。",
    "养护单位须配备项目负责人、技术负责人、安全员各一名，专职电工不少于六名。",
    "项目负责人须常驻本地，每月在岗不少于 20 天，离岗须提前书面报备并指定代理人。",
    "养护单位应建立智慧照明管理平台，接入单灯控制器数据，实现远程抄控与故障告警。",
    "平台数据须与甲方监管平台对接，接口协议采用 HTTPS，数据保留不少于三年。",
    "节能改造采用合同能源管理模式的，节电率按第三方检测机构出具的报告认定。",
    "改造后照度须满足《城市道路照明设计标准》CJJ 45 的规定，主干道平均照度不低于 20 勒克斯。",
    "废旧灯具与光源按危险废物管理规定处置，交由有资质的单位回收并出具处置凭证。",
    "养护期间的环境保护措施包括噪声控制、扬尘控制与光污染防治。",
    "夜间施工噪声不得超过 55 分贝，居民区周边作业须提前公告。",
    "施工临时用电须办理用电手续，配电箱设置漏电保护，电缆架空敷设并做警示标识。",
    "安全生产责任制落实到岗到人，每月组织一次安全教育培训，每季度组织一次应急演练。",
    "近三年内发生较大及以上安全生产责任事故的单位，不得参与本项目投标。",
]

IT_OWN = [
    "本项目采购台式计算机 420 台、便携式计算机 180 台，用于集团总部及下属单位的日常办公。",
    "整机须为原厂整机，不接受兼容机组装，投标时提供原厂授权与售后服务承诺函。",
    "处理器主频不低于 3.0GHz，核心数不少于 8 核，支持硬件虚拟化。",
    "内存容量不低于 16GB DDR4，主板提供不少于两个内存插槽，最大支持 64GB。",
    "存储采用 NVMe 固态硬盘，容量不低于 512GB，顺序读取速度不低于 3000MB/s。",
    "显示屏尺寸不小于 23.8 英寸，分辨率不低于 1920×1080，具备低蓝光认证。",
    "整机通过国家强制性产品认证（CCC）与节能产品认证，提供证书复印件。",
    "整机平均无故障时间不低于 30 万小时，投标时提供第三方检测报告。",
    "提供三年原厂上门保修，故障报修后 4 小时内响应，次工作日上门。",
    "保修期内硬盘不回收，涉密单位的数据安全要求按甲方保密制度执行。",
    "预装正版操作系统与办公软件，授权方式为 OEM 或批量授权，提供授权凭证。",
    "投标人须提供与投标产品同型号的样机一台，供评标现场查验，查验后退还。",
    "交付期为合同签订后 30 日内，交付地点为集团总部及各下属单位指定地点。",
    "交付时逐台验收，验收内容包括配置核对、通电测试、外设连通与资产标签粘贴。",
    "验收不合格的产品，投标人须在 5 个工作日内更换，逾期按合同约定承担违约责任。",
    "培训要求：为甲方技术人员提供不少于两场现场培训，内容包含日常维护与故障排查。",
    "备件要求：按采购量 3% 提供同型号备机，备机产权归甲方所有。",
    "资产管理系统对接：提供设备序列号、配置清单的批量导入模板。",
    "数据迁移：协助甲方完成旧设备的数据迁移，迁移过程须签署保密协议。",
    "废旧设备回收：按环保要求处置，提供回收证明，硬盘须做消磁或物理销毁。",
    "投标人须具备信息系统集成及服务资质，或提供同等能力的证明材料。",
    "项目团队须配备项目经理、技术负责人与售后工程师，人员名单在中标后不得随意更换。",
    "售后服务网点须覆盖甲方所有下属单位所在地，提供网点清单与联系方式。",
    "投标报价为含税总价，包含设备、运输、安装、培训与三年上门服务的全部费用。",
    "付款方式：验收合格后支付 95%，质保期满支付剩余 5%。",
    "合同签订后，投标人不得以任何理由变更产品型号或降低配置。",
    "知识产权：预装软件的授权须合法有效，因授权问题产生的纠纷由投标人承担。",
    "保密要求：投标人及其人员不得泄露甲方设备配置、网络架构与人员信息。",
    "应急保障：甲方重大活动期间，投标人须派驻技术人员现场保障。",
    "本项目不接受进口产品，所投产品须在国内生产。",
]

PROPERTY_OWN = [
    "本项目为产业园区物业管理服务，服务范围包括园区公共区域保洁、绿化养护、秩序维护与设施设备运行维护。",
    "园区占地面积 12.6 万平方米，建筑面积 28.4 万平方米，含研发楼 6 栋、配套商业 2 栋、地下车库 2 层。",
    "保洁服务包括公共通道、电梯厅、卫生间、地下车库与室外广场，每日清扫不少于两次。",
    "卫生间每小时巡检一次，补充耗材并记录，异味与积水须在 15 分钟内处理。",
    "绿化养护包括草坪修剪、乔灌木整形、病虫害防治与季节性花卉更换。",
    "草坪高度控制在 5 至 8 厘米，每月修剪两次，夏季适当增加频次。",
    "秩序维护实行 24 小时值班，主出入口设置双人岗，巡逻每两小时一次并打卡。",
    "访客管理采用预约登记，访客凭证件换取出入卡，离园时归还并核销。",
    "车辆管理采用车牌识别，临时车辆按公示标准收费，收费系统与甲方对账。",
    "消防管理包括消防设施巡检、疏散通道畅通与消防演练，每半年组织一次全员演练。",
    "设施设备运行维护包括供配电、给排水、电梯、空调、消防与安防六大系统。",
    "电梯困人事件接报后 15 分钟内到场，30 分钟内完成救援，救援过程全程记录。",
    "供配电系统每日抄表，每月分析负荷曲线，发现异常及时报告甲方。",
    "给排水系统每季度清洗水箱一次，水质检测每半年一次，报告存档。",
    "空调系统按季节切换运行模式，换季前完成滤网清洗与主机保养。",
    "报修响应：一般报修 30 分钟内到场，紧急报修 15 分钟内到场，2 小时内给出处理方案。",
    "服务人员统一着装、佩戴工牌，使用文明用语，接受甲方与入驻企业的监督。",
    "项目经理须具备物业管理师资格，且有三年以上同类园区管理经验。",
    "服务团队总人数不少于 68 人，其中秩序维护 26 人、保洁 24 人、工程 12 人、绿化 6 人。",
    "人员流动率控制在年 20% 以内，关键岗位离岗须提前 15 日报备并完成交接。",
    "培训体系包括入职培训、岗位技能培训与应急处置培训，每人每年不少于 24 学时。",
    "质量管理实行三级检查：班组日检、项目周检、公司月检，检查记录留存备查。",
    "客户满意度每季度调查一次，满意度低于 85% 的须提交整改方案。",
    "突发事件的应急预案包括停电、停水、火警、电梯困人、恶劣天气与公共卫生事件。",
    "应急物资储备包括应急照明、防汛沙袋、融雪剂、急救箱与备用发电机。",
    "节能管理：公共区域照明按季节调整开关时间，空调温度夏季不低于 26 摄氏度。",
    "垃圾分类按当地规定执行，设置四分类投放点，清运记录与去向可追溯。",
    "信息化管理：使用物业管理系统记录工单、巡检与投诉，数据向甲方开放查询。",
    "合同期内不得将本项目整体转包，专业分包须经甲方书面同意。",
    "服务期满前三个月开展交接准备，配合甲方与新服务单位完成资料、物资与人员交接。",
]

REPAIR_OWN = [
    "本项目为学校校舍维修改造，涉及教学楼外立面翻新、屋面防水、门窗更换与室内粉刷。",
    "教学楼建成于 2003 年，砖混结构，地上四层，建筑面积 6,240 平方米。",
    "外立面翻新包括基层处理、抗裂砂浆找平、外墙腻子与真石漆饰面。",
    "外墙施工采用双排脚手架，架体搭设须编制专项方案并组织专家论证。",
    "屋面防水采用 SBS 改性沥青防水卷材，厚度不小于 4 毫米，两道设防。",
    "屋面找坡不小于 2%，天沟、檐口、落水口等节点做附加层加强处理。",
    "防水施工完成后进行 24 小时蓄水试验，无渗漏方可进入下道工序。",
    "门窗更换为断桥铝合金中空玻璃窗，传热系数不高于 2.5W/(㎡·K)。",
    "外窗气密性不低于 6 级，水密性不低于 3 级，抗风压性能不低于 3 级。",
    "室内粉刷采用环保乳胶漆，VOC 含量符合国家标准，提供检测报告。",
    "施工期间学校正常上课，噪声作业安排在周末与假期，教学日禁止使用冲击钻。",
    "施工现场与教学区设置硬质围挡，围挡高度不低于 2.5 米，出入口设置警示标志。",
    "施工人员进出校园须登记，佩戴临时出入证，禁止进入非施工区域。",
    "建筑垃圾日产日清，运输车辆密闭，出场前冲洗轮胎。",
    "脚手架外侧满挂密目安全网，作业层铺满脚手板，设置防护栏杆与挡脚板。",
    "高处作业人员系挂安全带，安全带高挂低用，作业下方设置警戒区。",
    "临时用电采用 TN-S 系统，三级配电两级保护，配电箱防雨防尘。",
    "焊接作业办理动火审批，配备灭火器材与看火人，作业完毕检查确认无火种。",
    "工程质量等级要求合格，分部分项验收合格率 100%。",
    "材料进场须报验，主要材料提供合格证、检测报告与复试报告。",
    "真石漆颜色与质感须先做样板，经甲方与设计确认后方可大面积施工。",
    "工期为 120 日历天，须在秋季开学前完成外立面与门窗工程。",
    "因施工造成的原有设施损坏，由施工单位负责修复或赔偿。",
    "竣工资料包括施工日志、隐蔽验收记录、材料报验与检测报告、竣工图。",
    "保修期：屋面防水五年，外立面与门窗两年，室内粉刷两年。",
    "保修期内接到报修后 24 小时内到场，72 小时内修复。",
    "投标人须具备建筑工程施工总承包三级及以上资质，且具备安全生产许可证。",
    "项目经理须具备二级建造师资格，且有学校类项目施工经验。",
    "投标人须提供近三年同类工程业绩不少于两项，附合同与验收证明。",
    "本项目不接受联合体投标，不允许分包。",
]

# 招标文件里的公共条款：所有投标人都会照录，属于"应然相似"，必须被排除
TEMPLATE_CLAUSES = [
    "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
    "投标人须具有良好的商业信誉和健全的财务会计制度。",
    "参加本次采购活动前三年内，在经营活动中没有重大违法记录。",
    "投标文件须由法定代表人或其授权代表签署，并加盖公章。",
    "投标文件正本一份，副本四份，密封后递交。",
    "投标有效期为九十天，自投标截止之日起算。",
    "中标人须在收到中标通知书后三十日内与招标人签订合同。",
    "投标人须承诺不将本项目转包或违法分包。",
]

TENDER_RESTRICTIVE = [
    ("第二章 投标人须知", "投标人须在本区注册成立，或在本区设有分支机构，投标时提供营业执照或分支机构登记证明。"),
    ("第二章 投标人须知", "外地企业须在投标前完成进区备案手续，并提供备案证明。"),
    ("第三章 资格条件", "投标人注册资本不少于 5000 万元人民币。"),
    ("第三章 资格条件", "投标人成立满 8 年，以营业执照登记日期为准。"),
    ("第四章 技术要求", "投标人所投灯具须采用 PHILIPS 品牌 BVP281 系列或同档次产品。"),
    ("第四章 技术要求", "投标人须提供灯具制造商针对本项目的唯一授权书及原厂售后承诺。"),
    ("第五章 评标办法", "综合实力评审满分 20 分，由评委根据投标人的整体情况酌情评分。"),
    ("第五章 评标办法", "本项目评分标准为：技术部分 45 分、商务部分 25 分、价格部分 20 分、信誉部分 20 分，合计 110 分。"),
    ("第七章 政策扶持条款", "本项目专门面向中小企业采购，供应商须符合《政府采购促进中小企业发展管理办法》规定的小微企业标准。"),
]


# ---------------------------------------------------------------- 四个项目


def project_lighting() -> None:
    """项目一：强串标。甲乙同人编制、同机器、同账户、同 IP；乙戊共用加密锁；甲乙丙报价等差。"""
    root = OUT / "01-lighting-collusion"
    root.mkdir(parents=True, exist_ok=True)

    bidder_a = "上海昶垣照明工程有限公司"
    bidder_b = "上海澜奕电气设备有限公司"
    bidder_c = "上海珩屿光电科技有限公司"
    bidder_d = "上海戊申市政养护有限公司"
    bidder_e = "上海己未照明设备有限公司"
    credit = {
        bidder_a: "91310115MA1K3A01X1",
        bidder_b: "91310115MA1K3B02X2",
        bidder_c: "91310115MA1K3C03X3",
        bidder_d: "91310115MA1K3D04X4",
        bidder_e: "91310115MA1K3E05X5",
    }

    # 招标文件：常规条款 + 埋入的排他性条款
    sections: dict[str, list[str]] = {"第一章 项目概况": [
        "项目名称：2026 年度城区道路照明设施养护项目。",
        "养护期限：一年，自合同签订之日起算。",
        "最高限价：986.5 万元，投标报价超过最高限价的作否决投标处理。",
        "评标办法：综合评分法，技术 40 分、商务 20 分、价格 30 分、信誉 10 分。",
    ]}
    for heading, text in TENDER_RESTRICTIVE:
        sections.setdefault(heading, []).append(text)
    sections["第六章 合同条款"] = [
        "付款方式：按季度考核结果支付，考核不达标的扣减当期养护款。",
        "安全责任：养护期间发生的安全生产责任事故由养护单位承担。",
    ]
    sections["第八章 投标文件格式"] = TEMPLATE_CLAUSES[:4]
    write_docx(root / "招标文件.docx", "2026 年度城区道路照明设施养护项目招标文件", list(sections.items()))

    # 甲：基准稿
    paragraphs_a = [*LIGHTING_OWN, *TEMPLATE_CLAUSES[:4], "联系人：张某；联系电话：13800138000；电子邮箱：zb@changyuan.example"]
    write_docx(root / f"投标文件-{bidder_a}.docx", f"{bidder_a} 技术标", [("技术方案", paragraphs_a)])
    patch_docx(
        root / f"投标文件-{bidder_a}.docx",
        author="张工",
        last_modified_by="张工",
        company=bidder_a,
        created="2026-01-10T09:12:00Z",
        modified="2026-01-10T09:40:00Z",
        rsids=[f"00A1B2{i:02X}" for i in range(14)],
    )

    # 乙：甲的底稿改公司名，少量措辞，留一处甲的旧单位名（混装）
    paragraphs_b = []
    for index, text in enumerate(paragraphs_a):
        text = text.replace(bidder_a, bidder_b)
        if index % 5 == 2 and len(text) > 30:
            text = text.replace("应", "应当", 1).replace("须", "必须", 1)
        paragraphs_b.append(text)
    paragraphs_b.append(f"授权委托书：受托人 李某，原编制单位：{bidder_a}。")
    write_docx(root / f"投标文件-{bidder_b}.docx", f"{bidder_b} 技术标", [("技术方案", paragraphs_b)])
    patch_docx(
        root / f"投标文件-{bidder_b}.docx",
        author="张工",
        last_modified_by="张工",
        company=bidder_a,
        created="2026-01-10T09:16:30Z",
        modified="2026-01-10T09:44:00Z",
        rsids=[f"00A1B2{i:02X}" for i in range(14)],
    )

    # 丙：独立编写
    paragraphs_c = [text.replace("本项目", "本工程").replace("养护", "维护") for text in LIGHTING_OWN[8:]]
    paragraphs_c = [*paragraphs_c, *TEMPLATE_CLAUSES[:4], "联系人：王某；联系电话：13900139001；电子邮箱：tb@hengyu.example"]
    write_docx(root / f"投标文件-{bidder_c}.docx", f"{bidder_c} 技术标", [("技术方案", paragraphs_c)])
    patch_docx(
        root / f"投标文件-{bidder_c}.docx",
        author="王工",
        last_modified_by="王工",
        company=bidder_c,
        created="2026-01-11T14:02:00Z",
        modified="2026-01-11T16:20:00Z",
        rsids=[f"00C3D4{i:02X}" for i in range(9)],
    )

    # 丁：独立编写
    paragraphs_d = [text.replace("路灯", "道路灯具").replace("养护", "管养") for text in LIGHTING_OWN[4:20]]
    paragraphs_d = [*paragraphs_d, *TEMPLATE_CLAUSES[:4], "联系人：赵某；联系电话：13700137002"]
    write_docx(root / f"投标文件-{bidder_d}.docx", f"{bidder_d} 技术标", [("技术方案", paragraphs_d)])
    patch_docx(
        root / f"投标文件-{bidder_d}.docx",
        author="赵工",
        last_modified_by="赵工",
        company=bidder_d,
        created="2026-01-12T08:30:00Z",
        modified="2026-01-12T10:05:00Z",
        rsids=[f"00E5F6{i:02X}" for i in range(7)],
    )

    # 戊：独立编写，但与乙共用一把加密锁（关联企业常见表现）
    paragraphs_e = [text.replace("养护", "维保").replace("箱式变电站", "箱变") for text in LIGHTING_OWN[12:26]]
    paragraphs_e = [*paragraphs_e, *TEMPLATE_CLAUSES[:4], "联系人：钱某；联系电话：13600136003"]
    write_docx(root / f"投标文件-{bidder_e}.docx", f"{bidder_e} 技术标", [("技术方案", paragraphs_e)])
    patch_docx(
        root / f"投标文件-{bidder_e}.docx",
        author="钱工",
        last_modified_by="钱工",
        company=bidder_e,
        created="2026-01-12T11:20:00Z",
        modified="2026-01-12T13:40:00Z",
        rsids=[f"00G7H8{i:02X}" for i in range(6)],
    )

    write_platform(
        root / "开标一览表.xlsx",
        [
            {"name": bidder_a, "credit": credit[bidder_a], "price": 9865000, "ip": "10.20.30.41", "machine": "MACHINE-01", "create": "CREATE-01", "lock": "LOCK-01", "account": "6222-0001-0001", "uploaded": "2026-01-12 09:31:02"},
            {"name": bidder_b, "credit": credit[bidder_b], "price": 9890000, "ip": "10.20.30.41", "machine": "MACHINE-01", "create": "CREATE-02", "lock": "LOCK-02", "account": "6222-0001-0001", "uploaded": "2026-01-12 09:33:47"},
            {"name": bidder_c, "credit": credit[bidder_c], "price": 9915000, "ip": "10.20.31.77", "machine": "MACHINE-02", "create": "CREATE-03", "lock": "LOCK-03", "account": "6222-0009-0009", "uploaded": "2026-01-12 09:40:15"},
            {"name": bidder_d, "credit": credit[bidder_d], "price": 9938000, "ip": "10.20.32.15", "machine": "MACHINE-03", "create": "CREATE-04", "lock": "LOCK-04", "account": "6222-0015-0015", "uploaded": "2026-01-12 09:47:26"},
            {"name": bidder_e, "credit": credit[bidder_e], "price": 10087800, "ip": "10.20.33.88", "machine": "MACHINE-04", "create": "CREATE-05", "lock": "LOCK-02", "account": "6222-0018-0018", "uploaded": "2026-01-12 09:52:41"},
        ],
    )
    write_scores(
        root / "评标打分表.xlsx",
        [
            {"name": bidder_a, "tech": 36.5, "biz": 18.0, "price": 29.2, "credit": 8.0, "total": 91.7, "rank": 1},
            {"name": bidder_b, "tech": 35.0, "biz": 18.5, "price": 29.0, "credit": 8.0, "total": 90.5, "rank": 2},
            {"name": bidder_c, "tech": 33.0, "biz": 17.0, "price": 28.8, "credit": 7.0, "total": 85.8, "rank": 3},
            {"name": bidder_d, "tech": 31.5, "biz": 16.5, "price": 28.5, "credit": 6.0, "total": 82.5, "rank": 4},
            {"name": bidder_e, "tech": 29.0, "biz": 15.0, "price": 27.9, "credit": 5.0, "total": 76.9, "rank": 5},
        ],
        title="2026 年度城区道路照明设施养护项目",
    )

    manifest = {
        "slug": "01-lighting-collusion",
        "name": "2026 年度城区道路照明设施养护项目",
        "industry": "lighting",
        "procurement_mode": "公开招标",
        "jurisdiction": "gov",
        "summary": "五家投标人中，两家由同一人在同一台电脑编制、保证金从同一账户转出、文件从同一地址上传；另有一家与其中一家共用加密锁；三家报价呈等差。属于法定“视为串通”情形。",
        "bidders": [bidder_a, bidder_b, bidder_c, bidder_d, bidder_e],
        "files": {
            "tender": "招标文件.docx",
            "bids": {
                bidder_a: f"投标文件-{bidder_a}.docx",
                bidder_b: f"投标文件-{bidder_b}.docx",
                bidder_c: f"投标文件-{bidder_c}.docx",
                bidder_d: f"投标文件-{bidder_d}.docx",
                bidder_e: f"投标文件-{bidder_e}.docx",
            },
            "platform": "开标一览表.xlsx",
            "evaluation": "评标打分表.xlsx",
        },
        "expect": {
            "mid_grade": "重点核查",
            "must_hit_rules": ["B1-01", "B1-02", "B1-06", "B10-01", "B3-01"],
            "must_not_hit": "不得把照录招标文件的公共条款算成相似线索",
            "tender_check": "招标文件里应报出排他性条款，政策扶持条款不得报出",
        },
    }
    (root / "project.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[1/4] {root.name}：5 家投标人，强串标")


def project_it() -> None:
    """项目二：隐形关联。文件层面干净，关联只在企业信息里——靠实体关系图连起来。"""
    root = OUT / "02-it-hidden-links"
    root.mkdir(parents=True, exist_ok=True)

    names = [
        "上海坤元信息科技有限公司",
        "上海鼎立电子设备有限公司",
        "上海衡通办公设备有限公司",
        "上海翼展数码科技有限公司",
    ]
    credit = {
        names[0]: "91310104MA1K4A11X1",
        names[1]: "91310104MA1K4B12X2",
        names[2]: "91310104MA1K4C13X3",
        names[3]: "91310104MA1K4D14X4",
    }

    write_docx(
        root / "招标文件.docx",
        "集团总部办公终端设备采购项目招标文件",
        [
            ("第一章 项目概况", [
                "项目名称：2026 年集团总部及下属单位办公终端设备采购。",
                "采购内容：台式计算机 420 台、便携式计算机 180 台。",
                "最高限价：1,860 万元。",
                "评标办法：综合评分法，技术 45 分、商务 20 分、价格 30 分、信誉 5 分。",
            ]),
            ("第二章 投标人须知", [
                "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
                "投标人须具有良好的商业信誉和健全的财务会计制度。",
                "参加本次采购活动前三年内，在经营活动中没有重大违法记录。",
                "投标文件须由法定代表人或其授权代表签署，并加盖公章。",
            ]),
            ("第三章 技术要求", [
                "整机须为原厂整机，不接受兼容机组装。",
                "整机通过国家强制性产品认证（CCC）与节能产品认证。",
                "提供三年原厂上门保修，故障报修后 4 小时内响应。",
            ]),
        ],
    )

    # 四家各自独立编写：正文从不同段落切片、措辞不同、属性不同
    slices = [(0, 7), (7, 14), (14, 21), (21, 30)]
    contacts = [
        "联系人：孙某；联系电话：021-58881001",
        "联系人：周某；联系电话：021-58881002",
        "联系人：吴某；联系电话：021-58881003",
        "联系人：郑某；联系电话：021-58881004",
    ]
    authors = ["孙工", "周工", "吴工", "郑工"]
    for index, name in enumerate(names):
        start, end = slices[index]
        own = [
            text.replace("本项目", ["本项目", "本项采购", "本工程", "本采购包"][index])
            for text in IT_OWN[start:end]
        ]
        paragraphs = [*own, *TEMPLATE_CLAUSES[:4], contacts[index]]
        write_docx(root / f"投标文件-{name}.docx", f"{name} 投标技术文件", [("技术方案", paragraphs)])
        patch_docx(
            root / f"投标文件-{name}.docx",
            author=authors[index],
            last_modified_by=authors[index],
            company=name,
            created=f"2026-02-0{index + 2}T09:0{index}:00Z",
            modified=f"2026-02-0{index + 2}T17:2{index}:00Z",
            rsids=[f"0A1B2C{index}{i:02X}" for i in range(8 + index)],
        )

    write_platform(
        root / "开标一览表.xlsx",
        [
            {"name": names[0], "credit": credit[names[0]], "price": 17920000, "ip": "10.31.12.11", "machine": "PC-KY-01", "create": "CR-KY-01", "lock": "LK-101", "account": "6222-1101-0001", "uploaded": "2026-02-06 10:01:12"},
            {"name": names[1], "credit": credit[names[1]], "price": 18065000, "ip": "10.31.12.42", "machine": "PC-DL-02", "create": "CR-DL-02", "lock": "LK-102", "account": "6222-1102-0002", "uploaded": "2026-02-06 10:08:33"},
            {"name": names[2], "credit": credit[names[2]], "price": 18150000, "ip": "10.31.13.27", "machine": "PC-HT-03", "create": "CR-HT-03", "lock": "LK-103", "account": "6222-1103-0003", "uploaded": "2026-02-06 10:15:47"},
            {"name": names[3], "credit": credit[names[3]], "price": 18340000, "ip": "10.31.14.65", "machine": "PC-YZ-04", "create": "CR-YZ-04", "lock": "LK-104", "account": "6222-1104-0004", "uploaded": "2026-02-06 10:22:09"},
        ],
    )
    write_scores(
        root / "评标打分表.xlsx",
        [
            {"name": names[0], "tech": 41.0, "biz": 18.5, "price": 29.6, "credit": 4.5, "total": 93.6, "rank": 1},
            {"name": names[1], "tech": 39.5, "biz": 18.0, "price": 29.4, "credit": 4.5, "total": 91.4, "rank": 2},
            {"name": names[2], "tech": 37.0, "biz": 17.5, "price": 29.2, "credit": 4.0, "total": 87.7, "rank": 3},
            {"name": names[3], "tech": 35.5, "biz": 16.5, "price": 29.0, "credit": 4.0, "total": 85.0, "rank": 4},
        ],
        title="集团总部办公终端设备采购项目",
    )

    # 企业信息快照：坤元与鼎立同一股东、同一电话；鼎立与衡通同一注册地址
    write_snapshot(
        root / "企业信息快照.csv",
        [
            {"企业名称": names[0], "统一社会信用代码": credit[names[0]], "法定代表人": "孙某", "股东": "周某", "实际控制人": "周某", "主要高管": "孙某；周某", "注册地址": "上海市徐汇区宜山路 700 号 3 幢 501 室", "联系电话": "021-58881001", "电子邮箱域名": "kunyuan.example", "历史共同投标项目": "无", "数据截至": "2026-12-01"},
            {"企业名称": names[1], "统一社会信用代码": credit[names[1]], "法定代表人": "吴某", "股东": "周某", "实际控制人": "周某", "主要高管": "吴某", "注册地址": "上海市徐汇区宜山路 700 号 3 幢 502 室", "联系电话": "021-58881002", "电子邮箱域名": "dingli.example", "历史共同投标项目": "2025 年区教育局终端采购（与上海坤元信息科技有限公司共同参投）", "数据截至": "2026-12-01"},
            {"企业名称": names[2], "统一社会信用代码": credit[names[2]], "法定代表人": "郑某", "股东": "郑某", "实际控制人": "郑某", "主要高管": "郑某", "注册地址": "上海市徐汇区宜山路 700 号 3 幢 502 室", "联系电话": "021-58881003", "电子邮箱域名": "hengtong.example", "历史共同投标项目": "无", "数据截至": "2026-12-01"},
            {"企业名称": names[3], "统一社会信用代码": credit[names[3]], "法定代表人": "冯某", "股东": "冯某", "实际控制人": "冯某", "主要高管": "冯某", "注册地址": "上海市闵行区申北路 88 号 2 幢 201 室", "联系电话": "021-58881004", "电子邮箱域名": "yizhan.example", "历史共同投标项目": "无", "数据截至": "2026-12-01"},
        ],
    )

    manifest = {
        "slug": "02-it-hidden-links",
        "name": "集团总部办公终端设备采购项目",
        "industry": "it",
        "procurement_mode": "公开招标",
        "jurisdiction": "common",
        "summary": "四家投标文件的作者、制作设备、上传地址、报价都各不相同，文档层面查不出问题；但企业信息显示两家股东与联系电话相同、另一家与其同址，同一实际控制人串联三家。",
        "bidders": names,
        "files": {
            "tender": "招标文件.docx",
            "bids": {name: f"投标文件-{name}.docx" for name in names},
            "platform": "开标一览表.xlsx",
            "evaluation": "评标打分表.xlsx",
            "snapshot": "企业信息快照.csv",
        },
        "expect": {
            "mid_grade": "未发现异常或一般关注",
            "entity_clue": "实体关系图应把坤元、鼎立、衡通连成一个簇，理由是同一股东与同一地址",
            "point": "这是“文件干净、关系不干净”的典型，考的是实体服务而不是文档比对",
        },
    }
    (root / "project.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[2/4] {root.name}：4 家投标人，隐形关联")


def project_property() -> None:
    """项目三：陪标报价。四家报价严格等差、上传地址相同，但作者与设备各不相同。"""
    root = OUT / "03-property-price-pattern"
    root.mkdir(parents=True, exist_ok=True)

    names = [
        "上海安泰物业管理有限公司",
        "上海嘉禾物业服务有限公司",
        "上海恒信后勤服务有限公司",
        "上海瑞和设施管理有限公司",
    ]
    credit = {
        names[0]: "91310106MA1K5A21X1",
        names[1]: "91310106MA1K5B22X2",
        names[2]: "91310106MA1K5C23X3",
        names[3]: "91310106MA1K5D24X4",
    }

    write_docx(
        root / "招标文件.docx",
        "2026 年产业园区物业管理服务项目招标文件",
        [
            ("第一章 项目概况", [
                "项目名称：2026 年产业园区物业管理服务项目。",
                "服务范围：园区公共区域保洁、绿化养护、秩序维护与设施设备运行维护。",
                "最高限价：1,240 万元。",
                "评标办法：综合评分法，技术 40 分、商务 25 分、价格 25 分、信誉 10 分。",
            ]),
            ("第二章 投标人须知", [
                "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
                "投标人须具有良好的商业信誉和健全的财务会计制度。",
                "参加本次采购活动前三年内，在经营活动中没有重大违法记录。",
                "投标文件须由法定代表人或其授权代表签署，并加盖公章。",
            ]),
            ("第四章 服务要求", [
                "保洁每日清扫不少于两次，卫生间每小时巡检一次。",
                "秩序维护实行 24 小时值班，巡逻每两小时一次。",
                "报修响应：一般报修 30 分钟内到场，紧急报修 15 分钟内到场。",
            ]),
        ],
    )

    slices = [(0, 8), (8, 16), (16, 23), (23, 30)]
    contacts = [
        "联系人：何某；联系电话：021-63330001",
        "联系人：许某；联系电话：021-63330002",
        "联系人：邓某；联系电话：021-63330003",
        "联系人：曹某；联系电话：021-63330004",
    ]
    authors = ["何工", "许工", "邓工", "曹工"]
    for index, name in enumerate(names):
        start, end = slices[index]
        own = [
            text.replace("本项目", ["本项目", "本项服务", "本工程", "本服务包"][index])
            for text in PROPERTY_OWN[start:end]
        ]
        paragraphs = [*own, *TEMPLATE_CLAUSES[:4], contacts[index]]
        write_docx(root / f"投标文件-{name}.docx", f"{name} 物业管理服务方案", [("服务方案", paragraphs)])
        patch_docx(
            root / f"投标文件-{name}.docx",
            author=authors[index],
            last_modified_by=authors[index],
            company=name,
            created=f"2026-03-1{index}T08:3{index}:00Z",
            modified=f"2026-03-1{index}T16:1{index}:00Z",
            rsids=[f"0F1E2D{index}{i:02X}" for i in range(10)],
        )

    # 报价严格等差（12,000 元一档），上传地址四家完全相同——单一信号，够不上最高档
    write_platform(
        root / "开标一览表.xlsx",
        [
            {"name": names[0], "credit": credit[names[0]], "price": 12060000, "ip": "10.44.8.19", "machine": "PM-AT-01", "create": "CR-AT-01", "lock": "LK-201", "account": "6222-2201-0001", "uploaded": "2026-03-16 09:41:02"},
            {"name": names[1], "credit": credit[names[1]], "price": 12072000, "ip": "10.44.8.19", "machine": "PM-JH-02", "create": "CR-JH-02", "lock": "LK-202", "account": "6222-2202-0002", "uploaded": "2026-03-16 09:44:18"},
            {"name": names[2], "credit": credit[names[2]], "price": 12084000, "ip": "10.44.8.19", "machine": "PM-HX-03", "create": "CR-HX-03", "lock": "LK-203", "account": "6222-2203-0003", "uploaded": "2026-03-16 09:47:55"},
            {"name": names[3], "credit": credit[names[3]], "price": 12096000, "ip": "10.44.8.19", "machine": "PM-RH-04", "create": "CR-RH-04", "lock": "LK-204", "account": "6222-2204-0004", "uploaded": "2026-03-16 09:52:31"},
        ],
    )
    write_scores(
        root / "评标打分表.xlsx",
        [
            {"name": names[0], "tech": 34.0, "biz": 21.0, "price": 24.8, "credit": 8.0, "total": 87.8, "rank": 1},
            {"name": names[1], "tech": 33.0, "biz": 20.5, "price": 24.7, "credit": 7.5, "total": 85.7, "rank": 2},
            {"name": names[2], "tech": 32.0, "biz": 20.0, "price": 24.6, "credit": 7.0, "total": 83.6, "rank": 3},
            {"name": names[3], "tech": 31.0, "biz": 19.5, "price": 24.5, "credit": 6.5, "total": 81.5, "rank": 4},
        ],
        title="2026 年产业园区物业管理服务项目",
    )

    manifest = {
        "slug": "03-property-price-pattern",
        "name": "2026 年产业园区物业管理服务项目",
        "industry": "property",
        "procurement_mode": "公开招标",
        "jurisdiction": "common",
        "summary": "四家报价严格等差、上传地址完全相同，但作者、制作设备、保证金账户各不相同。属于报价规律性差异叠加单一环境信号，够不上法定情形。",
        "bidders": names,
        "files": {
            "tender": "招标文件.docx",
            "bids": {name: f"投标文件-{name}.docx" for name in names},
            "platform": "开标一览表.xlsx",
            "evaluation": "评标打分表.xlsx",
        },
        "expect": {
            "mid_grade": "疑似异常",
            "must_hit": "报价呈等差规律与上传 IP 相同，但不得升到重点核查",
            "point": "考的是分级尺度：单一信号只能到疑似异常",
        },
    }
    (root / "project.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[3/4] {root.name}：4 家投标人，陪标报价")


def project_repair() -> None:
    """项目四：干净对照。四家独立编制，只有照录招标文件的公共条款相似。"""
    root = OUT / "04-repair-clean"
    root.mkdir(parents=True, exist_ok=True)

    names = [
        "上海建工装饰工程有限公司",
        "上海明筑建筑工程有限公司",
        "上海同泰建设发展有限公司",
        "上海华宇建筑安装有限公司",
    ]
    credit = {
        names[0]: "91310108MA1K6A31X1",
        names[1]: "91310108MA1K6B32X2",
        names[2]: "91310108MA1K6C33X3",
        names[3]: "91310108MA1K6D34X4",
    }

    write_docx(
        root / "招标文件.docx",
        "某中学教学楼维修改造工程招标文件",
        [
            ("第一章 项目概况", [
                "项目名称：某中学教学楼维修改造工程。",
                "建筑面积：6,240 平方米，地上四层，砖混结构。",
                "最高限价：486 万元。",
                "评标办法：经评审的最低投标价法。",
            ]),
            ("第二章 投标人须知", [
                "投标人须具有独立承担民事责任的能力，提供有效营业执照副本复印件。",
                "投标人须具有良好的商业信誉和健全的财务会计制度。",
                "参加本次采购活动前三年内，在经营活动中没有重大违法记录。",
                "投标文件须由法定代表人或其授权代表签署，并加盖公章。",
            ]),
            ("第三章 资格条件", [
                "投标人须具备建筑工程施工总承包三级及以上资质，且具备安全生产许可证。",
                "项目经理须具备二级建造师资格，且有学校类项目施工经验。",
            ]),
        ],
    )

    slices = [(0, 8), (8, 15), (15, 23), (23, 30)]
    contacts = [
        "联系人：沈某；联系电话：021-54440001",
        "联系人：韩某；联系电话：021-54440002",
        "联系人：杨某；联系电话：021-54440003",
        "联系人：朱某；联系电话：021-54440004",
    ]
    authors = ["沈工", "韩工", "杨工", "朱工"]
    for index, name in enumerate(names):
        start, end = slices[index]
        own = [
            text.replace("本项目", ["本项目", "本工程", "本项工程", "本维修工程"][index])
            for text in REPAIR_OWN[start:end]
        ]
        # 只照录招标文件的公共条款，不额外共享正文
        paragraphs = [*own, *TEMPLATE_CLAUSES, contacts[index]]
        write_docx(root / f"投标文件-{name}.docx", f"{name} 施工组织设计", [("施工方案", paragraphs)])
        patch_docx(
            root / f"投标文件-{name}.docx",
            author=authors[index],
            last_modified_by=authors[index],
            company=name,
            created=f"2026-04-2{index}T09:1{index}:00Z",
            modified=f"2026-04-2{index}T18:0{index}:00Z",
            rsids=[f"0B2C3D{index}{i:02X}" for i in range(9)],
        )

    write_platform(
        root / "开标一览表.xlsx",
        [
            {"name": names[0], "credit": credit[names[0]], "price": 4520000, "ip": "10.52.6.21", "machine": "JG-ZS-01", "create": "CR-ZS-01", "lock": "LK-301", "account": "6222-3301-0001", "uploaded": "2026-04-27 09:35:12"},
            {"name": names[1], "credit": credit[names[1]], "price": 4680000, "ip": "10.52.6.88", "machine": "MZ-JZ-02", "create": "CR-JZ-02", "lock": "LK-302", "account": "6222-3302-0002", "uploaded": "2026-04-27 09:42:36"},
            {"name": names[2], "credit": credit[names[2]], "price": 4745000, "ip": "10.52.7.14", "machine": "TT-JS-03", "create": "CR-JS-03", "lock": "LK-303", "account": "6222-3303-0003", "uploaded": "2026-04-27 09:51:04"},
            {"name": names[3], "credit": credit[names[3]], "price": 4798000, "ip": "10.52.8.39", "machine": "HY-AZ-04", "create": "CR-AZ-04", "lock": "LK-304", "account": "6222-3304-0004", "uploaded": "2026-04-27 10:02:47"},
        ],
    )
    write_scores(
        root / "评标打分表.xlsx",
        [
            {"name": names[0], "tech": 0, "biz": 0, "price": 0, "credit": 0, "total": 4520000, "rank": 1},
            {"name": names[1], "tech": 0, "biz": 0, "price": 0, "credit": 0, "total": 4680000, "rank": 2},
            {"name": names[2], "tech": 0, "biz": 0, "price": 0, "credit": 0, "total": 4745000, "rank": 3},
            {"name": names[3], "tech": 0, "biz": 0, "price": 0, "credit": 0, "total": 4798000, "rank": 4},
        ],
        title="某中学教学楼维修改造工程（经评审的最低投标价法，表中为投标报价）",
    )

    manifest = {
        "slug": "04-repair-clean",
        "name": "某中学教学楼维修改造工程",
        "industry": "construction",
        "procurement_mode": "公开招标",
        "jurisdiction": "construction",
        "summary": "四家投标文件作者、设备、地址、报价均不同，正文各自编写，只有照录招标文件的公共条款相似。用来验证系统不制造假阳性。",
        "bidders": names,
        "files": {
            "tender": "招标文件.docx",
            "bids": {name: f"投标文件-{name}.docx" for name in names},
            "platform": "开标一览表.xlsx",
            "evaluation": "评标打分表.xlsx",
        },
        "expect": {
            "mid_grade": "未发现异常",
            "must_not_hit": "不得把照录招标文件的公共条款算成相似线索",
            "point": "干净对照：系统的价值也在于敢说“没问题”",
        },
    }
    (root / "project.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[4/4] {root.name}：4 家投标人，干净对照")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    project_lighting()
    project_it()
    project_property()
    project_repair()
    print(f"\n输出目录：{OUT}")
    print("每个项目目录下有一份 project.yaml，写明这是哪一类场景、预期结论是什么。")


if __name__ == "__main__":
    main()
