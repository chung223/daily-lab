#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Workbench Publish Audit — Workbench 交付閉環驗證器

問題（Step 1 實證）：
  2026-11-15 與 2026-11-22 兩次 Weekly Workbench 都做出了成品（Lab/ 下有成品），
  但都卡在「發佈到 GitHub」這一步，沒有被複製到 daily-lab/、沒有 README/meta、
  沒有寫 Lab/LOG.md、沒有 commit/push。
  結果：daily-lab 的公開 GitHub 頁面最後一筆停在 2026-11-08，
  而工作區 Lab/ 裡已經有 11-15、11-22 兩個未發佈成品。

  11-08 的 cron-path-audit 掃的是「cron job 引用了什麼壞路徑」；
  11-22 的 recap-delivery-verifier 掃的是「排程的 cron 產出是否真的落地」。
  兩者都不看「Lab 成品 → daily-lab → GitHub」這一段發佈鏈。

本工具做的事（唯讀，不修改任何檔案）：
  掃描 workspace/Lab/ 底下所有日期成品目錄，逐項驗證 10 個發佈鏈節點，
  輸出每個成品的完整度狀態與缺哪一步，並可輸出可直接貼上執行的修復指令。

用法：
  python3 workbench_publish_audit.py
  python3 workbench_publish_audit.py --format markdown --out /tmp/wb-publish-audit.md
  python3 workbench_publish_audit.py --format json
  python3 workbench_publish_audit.py --fix-plan      # 印出修復用的 shell 指令（不執行）
  python3 workbench_publish_audit.py --only 2026-11-22-recap-delivery-verifier

Exit code：
  0 = 所有成品皆完成發佈閉環
  1 = 有成品未完成發佈閉環
  2 = 執行錯誤（找不到 Lab/ 或 daily-lab/）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_WORKSPACE = Path("/Users/chung/.openclaw/workspace")
SLUG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")
REQUIRED_CODE_SUFFIXES = (".py", ".sh")


def run_git(repo: Path, args: list[str]) -> tuple[int, str]:
    """執行 git 指令，回傳 (returncode, stdout+stderr)。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"git 執行失敗: {exc}"
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def list_artifacts(lab_dir: Path) -> list[tuple[str, str, Path]]:
    """列出 Lab/ 下的日期成品目錄，回傳 (date, slug, path)。"""
    out: list[tuple[str, str, Path]] = []
    if not lab_dir.is_dir():
        return out
    for child in sorted(lab_dir.iterdir()):
        if not child.is_dir():
            continue
        m = SLUG_RE.match(child.name)
        if m:
            out.append((m.group(1), m.group(2), child))
    return out


def has_code(path: Path) -> tuple[bool, list[str]]:
    """資料夾內是否有可執行成品（.py / .sh）。"""
    found = sorted(
        p.name for p in path.iterdir()
        if p.is_file() and p.suffix in REQUIRED_CODE_SUFFIXES
    )
    return (bool(found), found)


def valid_meta(path: Path) -> tuple[bool, str]:
    """meta.json 是否存在且可解析。

    欄位要求採寬鬆標準以相容既有成品：`name` 必填，日期欄位 `date` 或
    `created_at` 至少一個存在即算合法（2026-10 以前的成品只有 created_at）。
    """
    if not path.is_file():
        return False, "meta.json 不存在"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return False, f"meta.json 無法解析: {exc}"
    if not isinstance(data, dict):
        return False, "meta.json 頂層不是 JSON 物件"
    if "name" not in data:
        return False, "meta.json 缺少必要欄位: name"
    if not ({"date", "created_at"} & set(data)):
        return False, "meta.json 缺少日期欄位（date 或 created_at）"
    return True, ""


def audit_one(
    date: str,
    slug: str,
    lab_path: Path,
    daily_lab: Path,
    daily_readme: Path,
    daily_changelog: Path,
    lab_log: Path,
    do_git: bool,
) -> dict:
    """驗證單一成品目錄的完整發佈閉鏈。"""
    name = lab_path.name
    mirror = daily_lab / name
    steps: list[dict] = []

    def step(key: str, label: str, ok: bool, detail: str = "", fix: str = "") -> None:
        steps.append({
            "key": key,
            "label": label,
            "ok": ok,
            "detail": detail,
            "fix": fix,
        })

    # 1. 成品目錄存在（列出時已確認，這裡仍做形式檢查）
    step("lab_dir", "Lab/ 成品目錄存在", lab_path.is_dir(), str(lab_path))

    # 2. 有可執行成品
    code_ok, code_files = has_code(lab_path)
    code_stems = [Path(f).stem for f in code_files]
    step(
        "code",
        "成品含可執行程式（.py/.sh）",
        code_ok,
        ", ".join(code_files) if code_files else "找不到 .py/.sh",
        f"在 {lab_path} 放入成品程式" if not code_ok else "",
    )

    # 3. README.md
    readme = lab_path / "README.md"
    readme_ok = readme.is_file() and readme.stat().st_size > 0
    step(
        "readme",
        "Lab/ 內有 README.md",
        readme_ok,
        f"{readme.stat().st_size} bytes" if readme.is_file() else "README.md 不存在",
        f"撰寫 {readme}" if not readme_ok else "",
    )

    # 4. meta.json
    meta_ok, meta_detail = valid_meta(lab_path / "meta.json")
    step("meta", "Lab/ 內有合法 meta.json", meta_ok, meta_detail or "OK",
         f"建立 {lab_path / 'meta.json'}（需含 name/title/date）" if not meta_ok else "")

    # 5. daily-lab 鏡像存在
    mirror_ok = mirror.is_dir()
    mirror_files = sorted(p.name for p in mirror.iterdir()) if mirror_ok else []
    step(
        "mirror",
        "daily-lab/ 有鏡像副本",
        mirror_ok,
        ", ".join(mirror_files) if mirror_ok else "鏡像目錄不存在",
        f"cp -R {lab_path}/ {mirror}/" if not mirror_ok else "",
    )

    # 6. daily-lab README 索引（既有索引列的是 slug 或目錄名）
    daily_readme_text = daily_readme.read_text(encoding="utf-8") if daily_readme.is_file() else ""
    idx_ok = slug in daily_readme_text or name in daily_readme_text
    step(
        "index",
        "daily-lab/README.md 索引列有此成品",
        idx_ok,
        "找到" if idx_ok else "README 索引未列",
        f"在 {daily_readme} 的索引表補上 {name}" if not idx_ok else "",
    )

    # 7. daily-lab CHANGELOG（既有格式為「Daily Lab YYYY-MM-DD:」或直接寫 slug）
    chg_text = daily_changelog.read_text(encoding="utf-8") if daily_changelog.is_file() else ""
    chg_ok = (
        slug in chg_text
        or name in chg_text
        or f"Daily Lab {date}" in chg_text
    )
    step(
        "changelog",
        "daily-lab/CHANGELOG.md 有紀錄",
        chg_ok,
        "找到" if chg_ok else "CHANGELOG 未列",
        f"在 {daily_changelog} 補上 {name} 條目" if not chg_ok else "",
    )

    # 8. Lab/LOG.md 一行（markdown 表格，欄位可能是 slug 或工具底檔名）
    log_text = lab_log.read_text(encoding="utf-8") if lab_log.is_file() else ""
    log_rows = [ln.strip().strip("|") for ln in log_text.splitlines()]
    log_ok = any(
        date in row and (slug in row or name in row or any(stem in row for stem in code_stems))
        for row in log_rows
    )
    step(
        "log",
        "Lab/LOG.md 有對應日期行",
        log_ok,
        "找到" if log_ok else "LOG.md 無對應行",
        f"在 {lab_log} 補一行: {date} | ... | {name}" if not log_ok else "",
    )

    # 9. git：有 commit 動到鏡像目錄
    commit_sha = ""
    commit_ok = False
    push_ok = False
    git_detail = "已跳過 git 檢查"
    if do_git:
        rc, out = run_git(daily_lab, ["log", "--format=%H", "--", f"{name}/"])
        if rc == 0 and out:
            commit_sha = out.splitlines()[0].strip()
            commit_ok = True
            git_detail = f"commit {commit_sha[:8]}"
        else:
            git_detail = "找不到動到該目錄的 commit"
        step("commit", "daily-lab git 有動到鏡像的 commit", commit_ok, git_detail,
             f"git -C {daily_lab} add -A && git -C {daily_lab} commit -m \"Workbench {date}: {slug}\"" if not commit_ok else "")
        # 10. 已推送到 origin/main
        if commit_ok:
            rc2, _ = run_git(daily_lab, ["rev-parse", "--verify", "origin/main"])
            if rc2 != 0:
                push_ok = False
                git_detail += "；origin/main 參照不存在，無法確認推送"
            else:
                rc3, _ = run_git(daily_lab, ["merge-base", "--is-ancestor", commit_sha, "origin/main"])
                push_ok = rc3 == 0
                git_detail += "；已推送 origin/main" if push_ok else "；尚未推送 origin/main"
        else:
            git_detail += "；無 commit 可檢查推送"
        step("pushed", "commit 已推送 origin/main", push_ok, git_detail,
             f"git -C {daily_lab} push origin main" if commit_ok and not push_ok else "")
    else:
        step("commit", "daily-lab git 有動到鏡像的 commit", True, "已跳過 git 檢查")
        step("pushed", "commit 已推送 origin/main", True, "已跳過 git 檢查")

    missing = [s for s in steps if not s["ok"]]
    return {
        "name": name,
        "date": date,
        "slug": slug,
        "path": str(lab_path),
        "complete": not missing,
        "status": "COMPLETE" if not missing else "INCOMPLETE",
        "steps": steps,
        "missing": [{"key": s["key"], "label": s["label"], "detail": s["detail"], "fix": s["fix"]}
                    for s in missing],
        "score": f"{len(steps) - len(missing)}/{len(steps)}",
    }


def build_fix_plan(results: list[dict], daily_lab: Path) -> list[str]:
    """依缺漏產生可執行的修復指令（僅列出，不自動執行）。"""
    lines: list[str] = []
    for r in results:
        if r["complete"]:
            continue
        lines.append(f"# {r['name']}")
        for m in r["missing"]:
            if m["fix"]:
                lines.append(f"  {m['fix']}")
        lines.append("")
    return lines


def render_text(results: list[dict], meta: dict) -> str:
    out: list[str] = []
    out.append("=" * 64)
    out.append("Workbench Publish Audit — Workbench 交付閉環驗證")
    out.append("=" * 64)
    out.append(f"掃描時間：{meta['scanned_at']}")
    out.append(f"Lab/：{meta['lab_dir']}")
    out.append(f"daily-lab/：{meta['daily_lab']}")
    out.append("")
    out.append(f"成品總數：{meta['total']}　完整：{meta['complete']}　未完成：{meta['incomplete']}")
    out.append("")
    for r in results:
        flag = "OK " if r["complete"] else "!! "
        out.append(f"{flag}{r['name']}  [{r['score']}]  {r['status']}")
        for s in r["steps"]:
            mark = "✓" if s["ok"] else "✗"
            detail = f" — {s['detail']}" if s["detail"] else ""
            out.append(f"    {mark} {s['label']}{detail}")
        if r["missing"]:
            out.append("    待補：")
            for m in r["missing"]:
                out.append(f"      · {m['label']}：{m['detail']}")
        out.append("")
    if meta["incomplete"]:
        out.append("-" * 64)
        out.append(f"結論：{meta['incomplete']} 個成品未完成發佈閉鏈（exit 1）")
    else:
        out.append("-" * 64)
        out.append("結論：所有成品皆完成發佈閉鏈（exit 0）")
    return "\n".join(out)


def render_markdown(results: list[dict], meta: dict) -> str:
    out: list[str] = []
    out.append("## 🔎 Workbench 交付閉環驗證")
    out.append("")
    out.append(f"- 掃描時間：{meta['scanned_at']}")
    out.append(f"- Lab/：`{meta['lab_dir']}`")
    out.append(f"- daily-lab/：`{meta['daily_lab']}`")
    out.append(f"- 成品總數 **{meta['total']}**｜完整 **{meta['complete']}**｜未完成 **{meta['incomplete']}**")
    out.append("")
    out.append("| 成品 | 完整度 | 狀態 | 缺漏 |")
    out.append("|---|---|---|---|")
    for r in results:
        miss = "<br>".join(m["label"] for m in r["missing"]) or "—"
        flag = "✅" if r["complete"] else "⚠️"
        out.append(f"| `{r['name']}` | {r['score']} | {flag} {r['status']} | {miss} |")
    out.append("")
    if meta["incomplete"]:
        out.append(f"### ❗ {meta['incomplete']} 個成品卡在發佈鏈")
        out.append("")
        for r in results:
            if r["complete"]:
                continue
            out.append(f"**{r['name']}**")
            for m in r["missing"]:
                fix = f" → `{m['fix']}`" if m["fix"] else ""
                out.append(f"- {m['label']}：{m['detail']}{fix}")
            out.append("")
    else:
        out.append("✅ 所有成品皆完成發佈閉鏈。")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="驗證 Lab/ 成品是否完成 Lab→daily-lab→GitHub 的發佈閉鏈"
    )
    ap.add_argument("--workspace", default=str(DEFAULT_WORKSPACE),
                    help="workspace 根目錄（預設 /Users/chung/.openclaw/workspace）")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--out", default=None, help="輸出到檔案（markdown/text）")
    ap.add_argument("--only", default=None, help="只驗證指定成品目錄名")
    ap.add_argument("--since", default=None,
                    help="只驗證日期大於等於 YYYY-MM-DD 的成品（只看近期，排除歷史包袱）")
    ap.add_argument("--fix-plan", action="store_true", help="額外印出修復用 shell 指令")
    ap.add_argument("--skip-git", action="store_true", help="跳過 git commit/push 檢查")
    args = ap.parse_args(argv)

    ws = Path(args.workspace).expanduser()
    lab_dir = ws / "Lab"
    daily_lab = ws / "daily-lab"
    if not lab_dir.is_dir():
        print(f"❌ 找不到 Lab/ 目錄: {lab_dir}", file=sys.stderr)
        return 2
    if not daily_lab.is_dir():
        print(f"❌ 找不到 daily-lab/ 目錄: {daily_lab}", file=sys.stderr)
        return 2

    artifacts = list_artifacts(lab_dir)
    if args.only:
        artifacts = [a for a in artifacts if a[2].name == args.only]
    if args.since:
        artifacts = [a for a in artifacts if a[0] >= args.since]
    if not artifacts:
        print(f"⚠️  Lab/ 下沒有符合日期命名的成品目錄: {lab_dir}", file=sys.stderr)
        return 2

    results = [
        audit_one(
            date, slug, path,
            daily_lab,
            daily_lab / "README.md",
            daily_lab / "CHANGELOG.md",
            lab_dir / "LOG.md",
            do_git=not args.skip_git,
        )
        for date, slug, path in artifacts
    ]

    complete = sum(1 for r in results if r["complete"])
    meta = {
        "scanned_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "lab_dir": str(lab_dir),
        "daily_lab": str(daily_lab),
        "total": len(results),
        "complete": complete,
        "incomplete": len(results) - complete,
        "results": results,
    }

    if args.format == "json":
        text = json.dumps(meta, ensure_ascii=False, indent=2)
    elif args.format == "markdown":
        text = render_markdown(results, meta)
    else:
        text = render_text(results, meta)

    if args.fix_plan:
        plan = build_fix_plan(results, daily_lab)
        if plan:
            text += "\n\n" + "=" * 64 + "\n修復指令（僅列出，未執行）\n" + "=" * 64 + "\n"
            text += "\n".join(plan)

    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"已寫入 {args.out}")
    else:
        print(text)

    return 0 if meta["incomplete"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
