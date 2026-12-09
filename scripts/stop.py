"""正常停止慧眼识标：让后端走退出流程，数据库一并关闭。

用法：python scripts/stop.py [--port 8765]
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

from _launcher import DEFAULT_PORT


def main() -> int:
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else DEFAULT_PORT
    url = f"http://127.0.0.1:{port}/api/admin/shutdown"
    request = urllib.request.Request(url, method="POST", data=b"", headers={"Origin": f"http://127.0.0.1:{port}"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 本机请求不走系统代理
    try:
        with opener.open(request, timeout=20) as response:
            print(json.loads(response.read().decode("utf-8")).get("message", "正在停止"))
        return 0
    except urllib.error.URLError:
        print(f"端口 {port} 上没有正在运行的慧眼识标。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
