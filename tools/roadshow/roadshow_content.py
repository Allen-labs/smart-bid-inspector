"""Single source of truth for approved slide order, titles and spoken scripts.

Only structural durations and slide IDs are constants.  Every product count,
case metric, run state, capability state and evidence reference comes from the
validated snapshot.  No function reads legacy decks or legacy demo numbers.
"""
from __future__ import annotations

from typing import Any

from roadshow_evidence import MAIN_ORDER, STATE_LABELS, EvidenceError

DURATIONS_12 = (35, 75, 75, 60, 85, 80, 60, 65, 55, 55, 45, 30)
DURATIONS_5 = (20, 30, 30, 25, 40, 35, 25, 30, 25, 25, 10, 5)


def primary(snapshot: dict[str, Any]) -> dict[str, Any]:
    return next(case for case in snapshot["cases"] if case["case_id"] == snapshot["primary_case_id"])


def primary_finding(snapshot: dict[str, Any]) -> dict[str, Any]:
    return primary(snapshot)["key_findings"][0]


def slide_titles(snapshot: dict[str, Any]) -> dict[str, str]:
    case = primary(snapshot)
    finding = primary_finding(snapshot)
    return {
        "S01": snapshot["product"]["name"],
        "S02": "材料、关联与依据：核查难点必须同时解决",
        "S03": "能力按同一条证据链联动",
        "S04": "与通用 Agent 的差异在可复核机制",
        "S05": f"实测：{case['bidder_count']} 家投标人，{case['finding_count']} 条线索，{case['association_group_count']} 个关联组",
        "S06": f"线索 {finding['rule_id']}：从命中到人工复核",
        "S07": f"{len(snapshot['capabilities'])} 项能力，共同支撑可复核证据链",
        "S08": "执行顺序与冲突取舍必须固定",
        "S09": "报告让每条线索回得到原件",
        "S10": "当前边界与规划必须分开陈述",
        "S11": f"{len(snapshot['cases'])} 组离线实测：同一套系统，不同结论",
        "S12": "让每条线索都回得到原件",
    }


def appendix_titles(snapshot: dict[str, Any]) -> dict[str, str]:
    return {
        "A00": f"{snapshot['product']['name']}｜技术证据附录",
        "A01": "RunStep 与六环：状态、耗时和来源",
        "A02": "融合矩阵：规则、模型意见与最终处理",
        "A03": f"案例证据：{snapshot['cases'][0]['name']} / {snapshot['cases'][1]['name']}",
        "A04": f"案例证据：{snapshot['cases'][2]['name']} / {snapshot['cases'][3]['name']}",
        "A05": "规则、格式与法规：清单和验证口径",
        "A06": "部署与安全：当前、依赖和规划",
        "A07": "性能结论必须连同测试条件阅读",
        "A08": "机制对比与能力三态",
        "A09": "Claims register：从页面回到证据",
        "A10": "证据链闭合，边界也说清楚",
    }


def _claims(snapshot: dict[str, Any], slide_id: str) -> list[str]:
    return sorted({claim["claim_id"] for claim in snapshot["claims"] if slide_id in claim["slide_ids"]})


def slide_scripts(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    titles = slide_titles(snapshot)
    product = snapshot["product"]
    case = primary(snapshot)
    finding = primary_finding(snapshot)
    rules, knowledge, formats = snapshot["rules"], snapshot["knowledge"], snapshot["formats"]
    pages = "、".join(str(item["page"]) for item in finding["evidence"])
    confidence = f"{finding['model_confidence']:g}"
    comparison_text = "；".join(f"{item['dimension']}：{item['system']}" for item in snapshot["comparison"])
    capability_text = "；".join(f"{item['name']}（{STATE_LABELS[item['state']]}）" for item in snapshot["capabilities"])
    pipeline_text = " → ".join(item["name"] for item in snapshot["pipeline"])
    conflict_text = "；".join(f"{item['name']}：{item['detail']}" for item in snapshot["conflict_policy"])
    outputs = "、".join(f"{item['name']}（{STATE_LABELS[item['state']]}）" for item in snapshot["report_outputs"])
    planned = [item for item in snapshot["planned_items"] if item["state"] == "planned"]
    planned_text = "；".join(f"{item['name']}：{item['detail']}" for item in planned) or "快照未登记规划项"
    case_text = "；".join(
        f"{item['name']}：{item['bidder_count']} 家、{item['finding_count']} 条、{item['association_group_count']} 组、{item['rating']}"
        for item in snapshot["cases"]
    )
    full = {
        "S01": f"各位评委好，今天汇报的产品是{product['name']}，定位是{product['subtitle']}。本次所有实测数字都来自同一份离线证据快照，证据编号 {snapshot['evidence_id'][:16]}，不使用历史页面或旧演示数字补齐。接下来用一条可复核证据链说明系统如何发现问题，也说明它在什么条件下不能下结论。",
        "S02": "招标人核查材料时，困难不是单纯阅读速度慢，而是三类问题相互叠加：材料篇幅大，跨文件关联隐蔽，最后还要回到页码、原文和规则依据。我们的设计重点因此不是多给一个聊天入口，而是让规则可执行、模型受约束、证据能回查、过程能复现。右侧总览截图来自本次离线环境，页面身份和截图哈希已经登记。",
        "S03": f"这一页说明能力如何串联。材料层登记 {len(formats['items'])} 类格式；规则层本次为标前 {rules['pre']} 条、标中 {rules['mid']} 条，共 {rules['total']} 条；知识层为 {knowledge['regulations']} 部法规、{knowledge['articles']} 条原文。解析之后先执行规则，再进入外部事实、模型意见、融合、检索与归纳，最后由人复核。数量只描述本次快照，不外推成未经测试的覆盖率或准确率。",
        "S04": f"与通用 Agent 直接读文件相比，差异在机制而不是话术。{comparison_text}。尤其需要强调：项目等级由判定逻辑计算，模型意见必须经过引文校验；缺资料时保留未分析状态，不把未知写成正常。以上每一项都能在技术附录找到对应来源与三态标识。",
        "S05": f"主案例是{case['name']}，离线 run 为 {case['run_id']}。本次有 {case['bidder_count']} 家投标人、{case['finding_count']} 条线索、{case['association_group_count']} 个关联组，项目结论为{case['rating']}，待复核 {case['pending_review_count']} 条。特征分布按本次报告绘制；另有 {case['unanalysed_count']} 项未分析，页面明确列出缺什么。这里讲的是一次可复算运行，不把结果说成监管认定，也不宣称未经第三方评测的准确率。",
        "S06": f"以 {finding['rule_id']}「{finding['title']}」走完整链路。规则命中后，模型意见为 {finding['model_opinion']}，置信度 {confidence}；引文逐字校验状态为 {finding['citation_passed']}，融合处理为 {finding['fusion_decision']}，人工状态为 {finding['review_status']}。证据登记页码为 {pages}，左侧对照截图与原始输入哈希均进入 claims register。模型可以解释和补证，但不能越过证据直接定级。",
        "S07": f"六项能力逐一说明边界：{capability_text}。当前已验证表示有离线 run 或导出元数据支撑；依赖条件表示需要外部数据或服务；规划表示尚未实现。路演时只操作当前已验证部分，遇到依赖项就展示条件说明，不用临时开关制造已经接通的假象。",
        "S08": f"执行顺序固定为：{pipeline_text}。冲突处理也必须固定：{conflict_text}。技术附录进一步展示 RunStep、六环状态和融合矩阵，因此这里说的顺序与取舍不是演示剧本，而是可以从追踪记录逐项核对的执行事实。",
        "S09": f"报告是证据回查入口，不是日志的简单导出。本次登记的输出包括{outputs}。网页、导出件和证据清单通过 run、finding、输入哈希和页码对应；复核状态随报告呈现。截图只证明本次页面状态，具体数字仍以快照中的 run 与 report 交叉校验结果为准。",
        "S10": f"边界必须先讲：系统辅助招标人和复核人员发现线索，不替代行政认定，不在缺资料时编结论。规划内容单独标识：{planned_text}。当前、依赖、规划三个状态在页面和附录同时使用，评委追问时按同一口径回答，不把计划接入的数据源说成已经部署。",
        "S11": f"最后用 {len(snapshot['cases'])} 组案例检验分级尺度。{case_text}。这些数字分别来自四个独立 run，并与 report、trace、export 元数据交叉核对。零线索案例同样完成链路，结论是本次未发现异常，而不是证明永远没有风险；非零案例也仍需人工复核。",
        "S12": f"总结一句话：{product['name']} 的价值不是替人宣布答案，而是让线索、规则、模型意见、原文页码和复核状态连成可复算的证据链。本次证据快照、逐页稿和技术附录使用同一编号。我的汇报到这里，谢谢各位评委。",
    }
    concise = {
        "S01": f"各位评委好，{product['name']} 用可复核证据链辅助招投标风险核查，所有数字来自本次离线快照。",
        "S02": "核查难在材料多、关联隐蔽、依据难回查，因此系统同时约束规则、模型、证据和过程。",
        "S03": f"本次快照登记 {len(formats['items'])} 类格式、{rules['total']} 条规则、{knowledge['regulations']} 部法规和 {knowledge['articles']} 条原文，按固定链路协同。",
        "S04": "通用 Agent 给答案，本系统给可回查证据：规则先行、引文校验、判定逻辑定级、缺资料如实标注。",
        "S05": f"主案例 {case['bidder_count']} 家、{case['finding_count']} 条线索、{case['association_group_count']} 组，结论{case['rating']}，另有 {case['unanalysed_count']} 项未分析。",
        "S06": f"{finding['rule_id']} 的模型意见为 {finding['model_opinion']}，引文通过校验，证据在页码 {pages}，最终仍需人工复核。",
        "S07": "六项能力都标明当前、依赖或规划；现场只演示当前已验证能力。",
        "S08": f"顺序固定为{pipeline_text}，模型不能越过证据直接定级。",
        "S09": f"登记输出包括{outputs}，每条线索可回到 run、finding、原件和页码。",
        "S10": "系统不替代认定；依赖与规划单独标识，不把未来能力说成现在已有。",
        "S11": case_text + "。四组结果说明系统既报风险，也保留干净对照。",
        "S12": "让每条线索回得到原件，让每项结论经得起复核。谢谢。",
    }
    result = []
    for index, slide_id in enumerate(MAIN_ORDER):
        result.append({
            "slide_id": slide_id,
            "number": index + 1,
            "title": titles[slide_id],
            "seconds_12": DURATIONS_12[index],
            "seconds_5": DURATIONS_5[index],
            "script": full[slide_id],
            "script_5": concise[slide_id],
            "claim_ids": _claims(snapshot, slide_id),
        })
    if sum(item["seconds_12"] for item in result) != 720 or sum(item["seconds_5"] for item in result) != 300:
        raise EvidenceError("脚本时长分配内部不一致")
    return result


def notes_by_slide(snapshot: dict[str, Any]) -> dict[str, str]:
    return {item["slide_id"]: item["script"] for item in slide_scripts(snapshot)}


def qa_entries(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    case = primary(snapshot)
    finding = primary_finding(snapshot)
    planned = [item["name"] for item in snapshot["planned_items"] if item["state"] == "planned"]
    dependencies = [item["name"] for item in snapshot["capabilities"] if item["state"] == "dependency"]
    return [
        {"question": "这些数字从哪里来，能否复算？", "answer": f"来自 evidence_id {snapshot['evidence_id']}。每个案例都有 run/report/trace/export 四类来源、输入 SHA256 和 claims 映射；主案例 run_id 为 {case['run_id']}。"},
        {"question": "模型是否直接决定风险等级？", "answer": "不直接决定。模型提供意见与理由，引文先逐字校验，融合与定级按登记的处理逻辑执行，最终保留人工复核状态。"},
        {"question": "主案例最关键的证据是什么？", "answer": f"展示 {finding['rule_id']}「{finding['title']}」及其页码、原文、输入哈希、融合结果和复核状态，而不是只展示一个风险分数。"},
        {"question": "零线索是否等于没有串标？", "answer": "不是。它只表示本次输入、规则和运行条件下未发现异常；未分析项必须单独披露，不能将未知写成正常。"},
        {"question": "是否公布准确率？", "answer": "只公布本次离线 run 的可复算结果，不把案例结果外推为第三方准确率。没有独立评测证据时不给准确率数字。"},
        {"question": "哪些能力依赖外部条件？", "answer": "、".join(dependencies) + "。依赖不满足时展示原因和空态，不用模拟数据冒充实时结果。" if dependencies else "本次快照未登记能力依赖项；仍以各 capability 的三态字段为准。"},
        {"question": "哪些内容是规划？", "answer": "、".join(planned) + "。这些条目标记为规划（未实现），不计入当前能力。" if planned else "本次快照未登记规划项。"},
        {"question": "性能数字能否用于其他环境？", "answer": f"性能部分状态为{STATE_LABELS[snapshot['performance']['state']]}，必须连同快照中的数据规模、并发、硬件、模型和运行条件阅读，不能直接外推。"},
        {"question": "截图如何防止拿旧图补数？", "answer": "截图使用内容寻址文件名并记录页面、时间、case/run、slide 映射；构建时重新核对 SHA256，缺图或 hash 改变即失败。"},
        {"question": "如何保护密钥和账号？", "answer": "证据准备器只提取白名单元数据，对输出做禁止字段和敏感文本检查；原始文件仅计算哈希，不读取或复制任何凭据文件。"},
    ]
