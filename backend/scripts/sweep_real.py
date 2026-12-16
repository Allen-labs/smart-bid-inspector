"""真实文件实测：把标前规则跑在全部真实招标文件上，看能不能跑、跑出多少候选。

用法：python backend/scripts/sweep_real.py [原始材料目录]
只做规则初筛，不调用模型；用于验证“七类特征的确定性规则可在 10 份样本上运行”。
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.inspection.rules import load_pre_rules, match  # noqa: E402
from app.inspection.units import split_units  # noqa: E402
from app.pipeline.parsing import parse  # noqa: E402

SAMPLES = Path(sys.argv[1]) if len(sys.argv) > 1 else BACKEND.parent / "testdata" / "roadshow" / "01-lighting-collusion"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rules = load_pre_rules()
    files = sorted((SAMPLES / "招标文件").glob("*.pdf")) + sorted(SAMPLES.glob("*.pdf"))
    print(f"规则 {len(rules)} 条，样本 {len(files)} 份\n")
    total_units = total_hits = 0
    categories: Counter[str] = Counter()
    for path in files:
        began = time.perf_counter()
        try:
            doc = parse(path)
        except Exception as exc:  # noqa: BLE001
            print(f"{path.name[:40]}  解析失败 {type(exc).__name__}")
            continue
        units = split_units(doc.parsed if hasattr(doc, "parsed") else doc)
        hits = [hit for unit in units for hit in match(unit.text, rules)]
        total_units += len(units)
        total_hits += len(hits)
        categories.update(hit.rule.category_name for hit in hits)
        seconds = time.perf_counter() - began
        print(
            f"{path.name[:38]:<38} 页 {doc.page_count:>3}  条款 {len(units):>5}  候选 {len(hits):>4}  "
            f"规则 {','.join(sorted({h.rule.id for h in hits}))[:60]}  {seconds:.1f}s",
            flush=True,
        )
    print(f"\n合计：条款 {total_units}，候选 {total_hits}，涉及类别 {dict(categories)}")


if __name__ == "__main__":
    main()
