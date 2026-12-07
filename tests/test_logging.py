# -*- coding: utf-8 -*-
"""日志轮转单测：N 份、超限切份、写满循环覆盖、重启续写。"""
import logging
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from core.logging import RoundRobinFileHandler


def _mk(root, count, maxb):
    h = RoundRobinFileHandler(root, "mod", maxb, count)
    h.setFormatter(logging.Formatter("%(message)s"))
    lg = logging.getLogger("t_" + str(id(h)))
    lg.handlers = [h]
    lg.setLevel(logging.INFO)
    lg.propagate = False
    return h, lg


def test_rotation_bounded_and_wrap():
    root = tempfile.mkdtemp()
    h, lg = _mk(root, 3, 50)
    for i in range(300):
        lg.info("line-%03d-padding-padding" % i)
    h.close()
    files = sorted(Path(root, "mod").glob("mod.log_*"))
    names = {p.name for p in files}
    # 只会有 1..3，不会有 log_4
    assert names <= {"mod.log_1", "mod.log_2", "mod.log_3"}, names
    assert len(files) == 3, "写满后应有 3 份"
    for p in files:
        assert p.stat().st_size <= 50 + 64, f"{p.name} 超限: {p.stat().st_size}"


def test_resume_appends_not_truncate():
    root = tempfile.mkdtemp()
    h, lg = _mk(root, 3, 1000)
    lg.info("first")
    h.close()
    h2, lg2 = _mk(root, 3, 1000)  # 重启：应续写当前份，不截断
    lg2.info("second")
    h2.close()
    txt = Path(root, "mod", "mod.log_1").read_text(encoding="utf-8")
    assert "first" in txt and "second" in txt


def test_single_file_before_roll():
    root = tempfile.mkdtemp()
    h, lg = _mk(root, 5, 10000)
    lg.info("hello")
    h.close()
    files = sorted(Path(root, "mod").glob("mod.log_*"))
    assert [p.name for p in files] == ["mod.log_1"]  # 未满只写 log_1


if __name__ == "__main__":
    import traceback

    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn(); print(f"PASS {name}")
        except AssertionError:
            failed += 1; print(f"FAIL {name}"); traceback.print_exc()
    raise SystemExit(1 if failed else 0)
