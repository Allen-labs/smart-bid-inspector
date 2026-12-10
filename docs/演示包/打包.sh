#!/usr/bin/env bash
# 把演示包打成 zip：在 smart-bid-inspector 目录下运行
#   bash docs/演示包/打包.sh
set -e
cd "$(dirname "$0")/../.."
python - <<'PY'
import shutil, pathlib
src = pathlib.Path('docs/演示包')
out = pathlib.Path('docs/慧眼识标-演示包-2026-12')
shutil.make_archive(str(out), 'zip', root_dir=str(src.parent), base_dir=src.name)
print('已生成', out.with_suffix('.zip'), round(out.with_suffix('.zip').stat().st_size / 1024 / 1024, 1), 'MB')
PY
