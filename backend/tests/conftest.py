"""测试环境：把内存仓库指到临时 SQLite，避免与本地运行库混用。"""
import os
import tempfile

_tmp_dir = tempfile.mkdtemp(prefix="workbench-test-")
os.environ.setdefault("WORKBENCH_DB", os.path.join(_tmp_dir, "workbench-test.sqlite3"))
