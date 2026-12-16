"""解析与要求抽取的冒烟演示：拿真实样本跑一遍，看抽到什么。

用法：
    python backend/scripts/parse_demo.py [样本目录]
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.pipeline.parsing import parse  # noqa: E402
from app.pipeline.requirements import Lexicon, extract  # noqa: E402

REPO = BACKEND.parent
# 样本目录：工程外的原始材料目录（招标文件、投标文件）
SAMPLES = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "testdata" / "roadshow" / "01-lighting-collusion"
PACK = REPO / "packs" / "lighting-maintenance" / "lexicon" / "requirements.yaml"


def main() -> None:
    lex = Lexicon.load(PACK)
    print(f"领域包：{PACK.relative_to(REPO)}")
    print(f"标记符号 {list(lex.markers)}  类别 {len(lex.kinds)} 类")

    files = (
        sorted(SAMPLES.glob("*.pdf")) + sorted((SAMPLES / "招标文件").glob("*.pdf")) + sorted(SAMPLES.glob("*.docx"))
    )
    print(f"样本 {len(files)} 份\n")

    total_reqs = 0
    for f in files:
        t0 = time.time()
        try:
            doc = parse(f)
        except Exception as exc:  # noqa: BLE001
            print(f"=== {f.name}\n  解析失败：{type(exc).__name__} {exc}\n")
            continue
        reqs = extract(doc, lex)
        dt = time.time() - t0
        total_reqs += len(reqs)
        md = doc.metadata
        kinds = Counter(r.kind for r in reqs)
        markers = Counter(r.marker for r in reqs if r.marker)

        print(f"=== {f.name}")
        print(
            f"  页 {doc.page_count}  块 {len(doc.blocks)}  "
            f"表格块 {sum(1 for b in doc.blocks if b.kind == 'table')}  "
            f"有文本层 {sum(1 for p in doc.pages if p.has_text_layer)}  坐标 {doc.has_coordinates}  "
            f"耗时 {dt:.1f}s"
        )
        print(
            f"  指纹：作者={md.author} 最后保存={md.last_modified_by} 公司={md.company} "
            f"应用={md.application} RSID={md.rsid_count} 自定义属性={len(md.custom_props)}"
        )
        print(f"  要求 {len(reqs)} 条  标记 {dict(markers)}")
        print(f"  类别 {dict(kinds)}")
        for r in reqs[:3]:
            flag = "".join(x for x in (r.marker or "", r.obligation or "") if x)
            print(f"    [{r.kind}] p{r.page_no} {flag} {r.text[:56]}")
        print()

    print(f"合计抽取要求 {total_reqs} 条")


if __name__ == "__main__":
    main()
