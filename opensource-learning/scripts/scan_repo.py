"""저장소의 기준 정보를 모아 JSON으로 출력한다.

사용법: python scan_repo.py <저장소 경로> [--depth 3]

출력 항목: git 정보(원격 주소, 브랜치, 커밋), 라이선스, 문서, 의존성·빌드 파일,
CI 설정, 서브모듈, 확장자별 파일 수, 폴더 트리.
파이썬 표준 라이브러리만 쓴다. 저장소 파일은 읽기만 하고 바꾸지 않는다.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter

# 자동 생성되거나 외부 라이브러리가 들어 있는 폴더. bin/은 소스 스크립트를 담는 저장소도 있어서 넣지 않는다.
IGNORED_DIRS = {
    ".git", "node_modules", "vendor", "dist", "build", "out", "target", ".next",
    "coverage", "__pycache__", ".venv", "venv", ".gradle", ".idea", ".vscode",
    "obj", "Library", "Temp", "Logs",
}

MANIFEST_NAMES = {
    "package.json", "requirements.txt", "pyproject.toml", "setup.py", "Pipfile",
    "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
    "Cargo.toml", "go.mod", "CMakeLists.txt", "Makefile", "Gemfile",
    "composer.json", "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    ".env.example", "pubspec.yaml", "Package.swift",
}
MANIFEST_SUFFIXES = (".csproj", ".sln", ".uproject")

DOC_PREFIXES = ("readme", "contributing", "code_of_conduct", "changelog")

LICENSE_HINTS = [
    ("MIT", "MIT License"),
    ("Apache-2.0", "Apache License"),
    ("GPL-3.0", "GNU GENERAL PUBLIC LICENSE\n                       Version 3"),
    ("GPL-2.0", "GNU GENERAL PUBLIC LICENSE\n                       Version 2"),
    ("LGPL", "GNU LESSER GENERAL PUBLIC LICENSE"),
    ("AGPL-3.0", "GNU AFFERO GENERAL PUBLIC LICENSE"),
    ("MPL-2.0", "Mozilla Public License Version 2.0"),
    ("BSD", "Redistribution and use in source and binary forms"),
    ("Unlicense", "This is free and unencumbered software"),
]

TREE_DIR_LIMIT = 30  # 한 폴더에서 보여줄 최대 항목 수. 넘치면 개수만 적는다.


def git(repo, *args):
    try:
        r = subprocess.run(["git", *args], cwd=repo, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_info(repo):
    if git(repo, "rev-parse", "--is-inside-work-tree") != "true":
        return {"is_git": False}
    remote = git(repo, "remote", "get-url", "origin")
    info = {
        "is_git": True,
        "remote": remote,
        "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "commit_full": git(repo, "rev-parse", "HEAD"),
        "commit_short": git(repo, "rev-parse", "--short=7", "HEAD"),
        "commit_date": git(repo, "log", "-1", "--format=%ad", "--date=short"),
        "github": None,
    }
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", remote or "")
    if m:
        info["github"] = {"owner": m.group(1), "repo": m.group(2)}
    return info


def detect_license(repo):
    for name in sorted(os.listdir(repo)):
        if name.lower().startswith(("license", "licence", "copying")):
            path = os.path.join(repo, name)
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(4000)
            guess = next((spdx for spdx, hint in LICENSE_HINTS if hint in text), None)
            return {"file": name, "guess": guess}
    return None


def submodules(repo):
    path = os.path.join(repo, ".gitmodules")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        return re.findall(r"^\s*path\s*=\s*(.+?)\s*$", f.read(), re.M)


def walk(repo):
    """제외 폴더를 건너뛰며 (상대 경로, 파일 이름 목록)을 돌려준다."""
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        rel = os.path.relpath(root, repo).replace(os.sep, "/")
        yield ("" if rel == "." else rel), sorted(files)


def tree(repo, depth):
    lines = []

    def visit(path, level):
        try:
            names = sorted(os.listdir(path))
        except OSError:
            return
        dirs = [n for n in names if os.path.isdir(os.path.join(path, n)) and n not in IGNORED_DIRS]
        files = [n for n in names if os.path.isfile(os.path.join(path, n))]
        entries = [(d, True) for d in dirs] + [(f, False) for f in files]
        for name, is_dir in entries[:TREE_DIR_LIMIT]:
            lines.append("  " * level + name + ("/" if is_dir else ""))
            if is_dir and level + 1 < depth:
                visit(os.path.join(path, name), level + 1)
        if len(entries) > TREE_DIR_LIMIT:
            lines.append("  " * level + f"... 외 {len(entries) - TREE_DIR_LIMIT}개")

    visit(repo, 0)
    return lines


def scan(repo, depth):
    manifests, docs, ci = [], [], []
    ext_counter = Counter()
    total = 0
    for rel, files in walk(repo):
        for name in files:
            total += 1
            path = f"{rel}/{name}" if rel else name
            ext_counter[os.path.splitext(name)[1].lower() or "(없음)"] += 1
            if name in MANIFEST_NAMES or name.endswith(MANIFEST_SUFFIXES):
                manifests.append(path)
            if name.lower().startswith(DOC_PREFIXES):
                docs.append(path)
            if rel.startswith(".github/workflows") or name in (".gitlab-ci.yml", ".travis.yml", "Jenkinsfile"):
                ci.append(path)
    return {
        "path": os.path.abspath(repo),
        "git": git_info(repo),
        "license": detect_license(repo),
        "docs": docs,
        "has_docs_dir": os.path.isdir(os.path.join(repo, "docs")),
        "manifests": manifests,
        "ci": ci,
        "submodules": submodules(repo),
        "total_files": total,
        "files_by_extension": dict(ext_counter.most_common(15)),
        "ignored_dirs": sorted(IGNORED_DIRS),
        "tree": tree(repo, depth),
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔에서 한글 경로가 깨지지 않게
    p = argparse.ArgumentParser(description="저장소 기준 정보를 JSON으로 출력한다.")
    p.add_argument("repo")
    p.add_argument("--depth", type=int, default=3)
    a = p.parse_args()
    if not os.path.isdir(a.repo):
        print(f"폴더가 아니다: {a.repo}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(scan(a.repo, a.depth), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
