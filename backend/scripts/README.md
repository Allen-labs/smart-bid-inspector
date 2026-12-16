# 后端脚本说明

以下脚本均从仓库根目录运行，使用后端虚拟环境的 Python（`scripts/_launcher.py` 会自动定位或创建；也可直接使用已配置的 Python 3.12 环境）。涉及登录的脚本不保存默认密码，密码通过 `SBI_DEMO_PASSWORD`、`--password` 或 `--password-file` 提供。

| 脚本 | 用途 | 用法 |
|---|---|---|
| `acceptance.py` | 按真实接口流程走一遍：初始化/登录 → 建项目 → 上传 → 标前与标中分析 → 对照 `testdata/answers.yaml` → 复核 → 导出 → 输出指标与 JSON | `python backend/scripts/acceptance.py [--base-url ...] [--repeat 2]` |
| `check_testdata.py` | 用带标准答案的样本跑分析并对照命中、漏报、误报 | 后端已启动后运行 `python backend/scripts/check_testdata.py [--base-url http://127.0.0.1:8765]` |
| `check_copy.py` | 用语守卫：扫描前端、后端、配置与规则包中给人看的中文，拦截禁用词、统一叫法、裸规则编号与内部团队名；`--dist` 额外扫描构建产物 | `python backend/scripts/check_copy.py [--dist]` |
| `check_template_refs.py` | 检查前端模板引用在生产构建下能否绑定，避免字符串 ref 静默失效 | `python backend/scripts/check_template_refs.py` |
| `smoke.py` | 冒烟测试材料管理链路（健康检查、建项目、建投标人、上传、分开列出、删除），不跑分析 | `python backend/scripts/smoke.py --samples testdata/roadshow/01-lighting-collusion`；密码用 `SBI_DEMO_PASSWORD` 或 `--password` |
| `parse_demo.py` | 解析与招标要求抽取的冒烟检查，打印抽到的条款与数量 | `python backend/scripts/parse_demo.py [样本目录]`，默认 `testdata/roadshow/01-lighting-collusion` |
| `sweep_real.py` | 只用规则对样本目录跑标前初筛，观察规则可运行性与候选分布，不调用模型 | `python backend/scripts/sweep_real.py [原始材料目录]` |
| `probe_model.py` | 探测 OpenAI 兼容模型网关的可达性、结构化输出、工具调用、上下文与速度等能力；结果写入 `config/llm.probe.json`（不含密钥） | 配置 `.env` 后运行 `python backend/scripts/probe_model.py [--all]` |

退出码：检查类脚本失败返回非 0；`check_copy.py` 失败必须为 0 才能提交。用语豁免只用于必须逐字保留的法规与政策原文引用（`copy-ok` 标记），会单独统计。