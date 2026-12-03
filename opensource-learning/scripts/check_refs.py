"""결과 md에 백틱으로 적힌 파일 경로가 저장소에 실제로 있는지 검사한다.

사용법: python check_refs.py <저장소 경로> <md 파일 또는 폴더> [...]

- 코드 블록(```) 안은 검사하지 않는다. 인라인 백틱(`...`)만 검사한다.
- '/'가 들어 있으면 저장소 루트 기준 상대 경로로 본다.
- '/'가 없는 파일 이름(예: package.json)은 저장소 어디에든 있으면 통과한다.
- 경로처럼 보이지 않는 것(명령어, 함수 이름 등)은 건너뛴다.

종료 코드: 0 = 모두 존재, 1 = 없는 경로가 있음, 2 = 사용법 오류
"""
import os
import re
import sys

# 경로로 판단할 확장자. 'scripts.dev'처럼 점이 들어간 일반 단어를 경로로 오인하지 않기 위해 목록으로 제한한다.
PATH_EXTS = {
    "c", "h", "cc", "cpp", "hpp", "cs", "java", "kt", "kts", "go", "rs", "py", "rb",
    "php", "js", "jsx", "mjs", "cjs", "ts", "tsx", "vue", "svelte", "swift", "m",
    "dart", "lua", "sh", "bat", "ps1", "html", "css", "scss", "json", "yml", "yaml",
    "toml", "xml", "ini", "cfg", "conf", "md", "txt", "gradle", "sql", "proto",
    "csproj", "sln", "unity", "prefab", "asset", "lock", "env", "example",
}
EXTLESS_NAMES = {"Makefile", "Dockerfile", "LICENSE", "Jenkinsfile", "Gemfile", "Procfile"}
SKIP_DIRS = {".git", "node_modules"}

INLINE_CODE = re.compile(r"`([^`\n]+)`")
LINE_SUFFIX = re.compile(r"(#L\d+(-L\d+)?|:\d+(-\d+)?)$")


def looks_like_path(s):
    if " " in s or s.startswith(("http://", "https://", "-", "$")) or "*" in s:
        return False
    s = s.rstrip("/")
    name = s.split("/")[-1]
    if name in EXTLESS_NAMES:
        return True
    if "/" in s and re.fullmatch(r"[\w.\-/@]+", s):
        return True
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext in PATH_EXTS


def all_names(repo):
    names = set()
    for _, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        names.update(files)
        names.update(dirs)
    return names


def md_files(args):
    for a in args:
        if os.path.isdir(a):
            for n in sorted(os.listdir(a)):
                if n.endswith(".md"):
                    yield os.path.join(a, n)
        else:
            yield a


def refs_in(md_path):
    in_fence = False
    with open(md_path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for m in INLINE_CODE.finditer(line):
                ref = LINE_SUFFIX.sub("", m.group(1).strip())
                if ref.startswith("./"):
                    ref = ref[2:]
                if looks_like_path(ref):
                    yield lineno, ref


def check(repo, md_paths):
    names = None
    missing = []
    for md in md_paths:
        for lineno, ref in refs_in(md):
            target = ref.rstrip("/")
            if "/" in target:
                ok = os.path.exists(os.path.join(repo, *target.split("/")))
            else:
                if names is None:
                    names = all_names(repo)
                ok = target in names
            if not ok:
                missing.append((md, lineno, ref))
    return missing


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3 or not os.path.isdir(sys.argv[1]):
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    repo, targets = sys.argv[1], list(md_files(sys.argv[2:]))
    missing = check(repo, targets)
    for md, lineno, ref in missing:
        print(f"없음: {os.path.basename(md)}:{lineno}  `{ref}`")
    print(f"검사한 파일 {len(targets)}개, 없는 경로 {len(missing)}개")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
