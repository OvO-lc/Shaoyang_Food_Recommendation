"""项目启动入口。

用法:
    python run.py                # 启动服务并自动打开浏览器
    python run.py --no-browser   # 仅启动服务
"""
from foodrec.server import run

if __name__ == "__main__":
    import sys

    run(open_browser="--no-browser" not in sys.argv)
