"""测试包：统一离屏 Qt，并把项目根加入 sys.path。

``python -m unittest discover -s tests -v`` 不经过 conftest，因此这里做一次性环境准备。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
