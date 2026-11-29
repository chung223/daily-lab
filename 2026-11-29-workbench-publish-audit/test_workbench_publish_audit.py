#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""workbench_publish_audit.py 的單元測試（不依賴外部套件，純 unittest）。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbench_publish_audit as wpa  # noqa: E402


class TempWorkspace:
    """建立假的 workspace 結構，回傳 Lab/ 與 daily-lab/ 路徑。"""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.lab = self.root / "Lab"
        self.daily = self.root / "daily-lab"
        self.lab.mkdir()
        self.daily.mkdir()
        (self.daily / "README.md").write_text("# Index\n\n| 2026-11-08-cron-path-audit | x |\n", encoding="utf-8")
        (self.daily / "CHANGELOG.md").write_text("# Changelog\n\n## 2026-11-08-cron-path-audit\n- 初始\n", encoding="utf-8")
        (self.lab / "LOG.md").write_text(
            "| 日期 | 狀態 | 說明 |\n|---|---|---|\n"
            "| 2026-11-08 | 完成 | 2026-11-08-cron-path-audit：Cron 路徑健檢 |\n",
            encoding="utf-8",
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()
        return False

    def make_artifact(self, name: str, *, readme=True, meta=True, code=True,
                      mirror=False, index=False, changelog=False, log=False):
        d = self.lab / name
        d.mkdir(parents=True)
        if code:
            (d / "tool.py").write_text("# tool\n", encoding="utf-8")
        if readme:
            (d / "README.md").write_text("# readme\n", encoding="utf-8")
        if meta:
            (d / "meta.json").write_text(json.dumps(
                {"name": name, "title": "t", "date": name[:10]}, ensure_ascii=False), encoding="utf-8")
        if mirror:
            m = self.daily / name
            m.mkdir()
            for f in d.iterdir():
                (m / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        if index:
            p = self.daily / "README.md"
            p.write_text(p.read_text(encoding="utf-8") + f"\n| {name} | ok |\n", encoding="utf-8")
        if changelog:
            p = self.daily / "CHANGELOG.md"
            p.write_text(p.read_text(encoding="utf-8") + f"\n## {name}\n- 補登\n", encoding="utf-8")
        if log:
            p = self.lab / "LOG.md"
            p.write_text(p.read_text(encoding="utf-8") + f"| {name[:10]} | 完成 | {name}：成品 |\n", encoding="utf-8")
        return d


class ListArtifactsTest(unittest.TestCase):
    def test_only_date_named_dirs(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-08-cron-path-audit")
            ws.make_artifact("2026-11-15-outbound-reply-tracker")
            (ws.lab / "not-a-date").mkdir()
            (ws.lab / "README.md").write_text("x", encoding="utf-8")
            arts = wpa.list_artifacts(ws.lab)
            self.assertEqual([a[2].name for a in arts],
                             ["2026-11-08-cron-path-audit", "2026-11-15-outbound-reply-tracker"])
            self.assertEqual(arts[0][0], "2026-11-08")
            self.assertEqual(arts[0][1], "cron-path-audit")

    def test_missing_dir_returns_empty(self):
        self.assertEqual(wpa.list_artifacts(Path("/nonexistent/xyz")), [])


class MetaTest(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text(json.dumps({"name": "a", "title": "b", "date": "2026-01-01"}), encoding="utf-8")
            ok, detail = wpa.valid_meta(p)
            self.assertTrue(ok, detail)

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as t:
            ok, detail = wpa.valid_meta(Path(t) / "meta.json")
            self.assertFalse(ok)
            self.assertIn("不存在", detail)

    def test_broken_json(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text("{not json", encoding="utf-8")
            ok, detail = wpa.valid_meta(p)
            self.assertFalse(ok)
            self.assertIn("無法解析", detail)

    def test_missing_required_key(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text(json.dumps({"title": "b"}), encoding="utf-8")
            ok, detail = wpa.valid_meta(p)
            self.assertFalse(ok)
            self.assertIn("name", detail)

    def test_created_at_counts_as_date(self):
        """2026-10 以前的成品只有 created_at，應視為合法。"""
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text(json.dumps({"name": "a", "created_at": "2026-10-04"}), encoding="utf-8")
            ok, detail = wpa.valid_meta(p)
            self.assertTrue(ok, detail)

    def test_missing_date_field(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text(json.dumps({"name": "a"}), encoding="utf-8")
            ok, detail = wpa.valid_meta(p)
            self.assertFalse(ok)
            self.assertIn("日期", detail)

    def test_not_object(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "meta.json"
            p.write_text("[1,2]", encoding="utf-8")
            ok, _ = wpa.valid_meta(p)
            self.assertFalse(ok)


class HasCodeTest(unittest.TestCase):
    def test_py_and_sh_counted(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "a.py").write_text("x", encoding="utf-8")
            (d / "b.sh").write_text("x", encoding="utf-8")
            (d / "README.md").write_text("x", encoding="utf-8")
            ok, files = wpa.has_code(d)
            self.assertTrue(ok)
            self.assertEqual(files, ["a.py", "b.sh"])

    def test_no_code(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "README.md").write_text("x", encoding="utf-8")
            ok, _ = wpa.has_code(d)
            self.assertFalse(ok)


class AuditOneTest(unittest.TestCase):
    def _audit(self, ws, name, **kw):
        d = ws.make_artifact(name, **kw)
        return wpa.audit_one(
            name[:10], name[11:], d,
            ws.daily, ws.daily / "README.md", ws.daily / "CHANGELOG.md", ws.lab / "LOG.md",
            do_git=False,
        )

    def test_fully_complete_artifact(self):
        with TempWorkspace() as ws:
            r = self._audit(ws, "2026-11-08-cron-path-audit",
                            mirror=True, index=True, changelog=True, log=True)
            self.assertTrue(r["complete"], r["missing"])
            self.assertEqual(r["status"], "COMPLETE")
            self.assertEqual(r["score"], "10/10")

    def test_bare_artifact_reports_all_missing(self):
        """只有 Lab/ 成品、沒做任何發佈動作 → 缺鏡像/索引/CHANGELOG/LOG 四項。"""
        with TempWorkspace() as ws:
            r = self._audit(ws, "2026-11-15-outbound-reply-tracker")
            self.assertFalse(r["complete"])
            keys = {m["key"] for m in r["missing"]}
            self.assertEqual(keys, {"mirror", "index", "changelog", "log"})
            # code + lab_dir + readme + meta + git(跳過) 應為通過
            passed = {s["key"] for s in r["steps"] if s["ok"]}
            self.assertIn("code", passed)
            self.assertIn("lab_dir", passed)
            self.assertIn("readme", passed)
            self.assertIn("meta", passed)

    def test_missing_readme_and_meta(self):
        with TempWorkspace() as ws:
            r = self._audit(ws, "2026-11-15-outbound-reply-tracker",
                            readme=False, meta=False, mirror=True,
                            index=True, changelog=True, log=True)
            self.assertFalse(r["complete"])
            self.assertEqual({m["key"] for m in r["missing"]}, {"readme", "meta"})

    def test_missing_readme_only(self):
        with TempWorkspace() as ws:
            r = self._audit(ws, "2026-11-15-outbound-reply-tracker",
                            readme=False, meta=True, mirror=True,
                            index=True, changelog=True, log=True)
            self.assertFalse(r["complete"])
            self.assertEqual([m["key"] for m in r["missing"]], ["readme"])

    def test_missing_code(self):
        with TempWorkspace() as ws:
            r = self._audit(ws, "2026-11-15-outbound-reply-tracker",
                            code=False, mirror=True, index=True, changelog=True, log=True)
            self.assertIn("code", {m["key"] for m in r["missing"]})

    def test_log_line_must_match_date_and_slug(self):
        with TempWorkspace() as ws:
            d = ws.make_artifact("2026-11-15-outbound-reply-tracker",
                                 mirror=True, index=True, changelog=True)
            # LOG.md 只有 11-08 的行
            r = wpa.audit_one("2026-11-15", "outbound-reply-tracker", d,
                              ws.daily, ws.daily / "README.md",
                              ws.daily / "CHANGELOG.md", ws.lab / "LOG.md", do_git=False)
            self.assertIn("log", {m["key"] for m in r["missing"]})

    def test_fix_plan_generates_commands(self):
        with TempWorkspace() as ws:
            self._audit(ws, "2026-11-15-outbound-reply-tracker")
            arts = wpa.list_artifacts(ws.lab)
            results = [wpa.audit_one(a[0], a[1], a[2], ws.daily,
                                     ws.daily / "README.md", ws.daily / "CHANGELOG.md",
                                     ws.lab / "LOG.md", do_git=False) for a in arts]
            plan = wpa.build_fix_plan(results, ws.daily)
            joined = "\n".join(plan)
            self.assertIn("2026-11-15-outbound-reply-tracker", joined)
            self.assertIn("cp -R", joined)


class CliTest(unittest.TestCase):
    def _run(self, args):
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "workbench_publish_audit.py"), *args],
            capture_output=True, text=True,
        )

    def test_missing_workspace_exit2(self):
        p = self._run(["--workspace", "/nonexistent/ws"])
        self.assertEqual(p.returncode, 2)
        self.assertIn("找不到", p.stderr)

    def test_json_format(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-15-outbound-reply-tracker")
            p = self._run(["--workspace", str(ws.root), "--format", "json", "--skip-git"])
            self.assertEqual(p.returncode, 1)  # 有未完成 → exit 1
            data = json.loads(p.stdout)
            self.assertEqual(data["total"], 1)
            self.assertEqual(data["incomplete"], 1)
            self.assertEqual(data["results"][0]["name"], "2026-11-15-outbound-reply-tracker")

    def test_markdown_out_file(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-15-outbound-reply-tracker")
            out = Path(tempfile.gettempdir()) / "wpa_test_out.md"
            p = self._run(["--workspace", str(ws.root), "--format", "markdown",
                           "--out", str(out), "--skip-git"])
            self.assertEqual(p.returncode, 1)
            self.assertTrue(out.is_file())
            body = out.read_text(encoding="utf-8")
            self.assertIn("Workbench 交付閉環驗證", body)
            self.assertIn("2026-11-15-outbound-reply-tracker", body)
            out.unlink(missing_ok=True)

    def test_all_complete_exit0(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-08-cron-path-audit",
                             mirror=True, index=True, changelog=True, log=True)
            p = self._run(["--workspace", str(ws.root), "--skip-git"])
            self.assertEqual(p.returncode, 0, p.stdout)
            self.assertIn("COMPLETE", p.stdout)

    def test_only_filter(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-08-cron-path-audit")
            ws.make_artifact("2026-11-15-outbound-reply-tracker")
            p = self._run(["--workspace", str(ws.root), "--only",
                           "2026-11-15-outbound-reply-tracker", "--skip-git"])
            data = json.loads(p.stdout) if False else None
            self.assertEqual(p.returncode, 1)
            self.assertIn("2026-11-15-outbound-reply-tracker", p.stdout)
            self.assertNotIn("2026-11-08-cron-path-audit", p.stdout)

    def test_since_filter(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-08-cron-path-audit")
            ws.make_artifact("2026-11-15-outbound-reply-tracker")
            p = self._run(["--workspace", str(ws.root), "--since", "2026-11-10", "--skip-git"])
            self.assertEqual(p.returncode, 1)
            self.assertIn("2026-11-15-outbound-reply-tracker", p.stdout)
            self.assertNotIn("2026-11-08-cron-path-audit", p.stdout)

    def test_since_excludes_all_returns_exit2(self):
        with TempWorkspace() as ws:
            ws.make_artifact("2026-11-08-cron-path-audit")
            p = self._run(["--workspace", str(ws.root), "--since", "2026-12-01", "--skip-git"])
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
