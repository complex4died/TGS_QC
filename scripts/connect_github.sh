#!/usr/bin/env bash
# First publication only. Run from a normal local terminal.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=complex4died/TGS_QC
remote="https://github.com/$repo.git"
if [[ "${1:-}" != "" && "${1:-}" != "--create" ]]; then
    echo "Usage: bash scripts/connect_github.sh [--create]" >&2
    exit 2
fi
if [[ "$(gh api user --jq .login)" != "${repo%/*}" ]]; then
    echo "请先用 gh auth login 登录 ${repo%/*}。" >&2
    exit 1
fi
if [[ "${1:-}" == "--create" ]]; then
    gh repo create "$repo" --private --description "ONT FASTQ quality control and reporting"
fi
if [[ "$(gh repo view "$repo" --json visibility --jq .visibility)" != PRIVATE ]]; then
    echo "未确认目标为私有仓库，停止推送。" >&2
    exit 1
fi
git_gh() {
    git -c credential.helper= -c 'credential.helper=!gh auth git-credential' "$@"
}
refs=$(git_gh ls-remote "$remote")
if [[ -n "$refs" ]]; then
    echo "远程已有提交或引用，停止初始化，避免覆盖已有历史。" >&2
    exit 1
fi
if [[ ! -e .git ]]; then
    git init -b main
fi
if [[ "$(git branch --show-current)" != main ]]; then
    echo "本地不在 main 分支，停止。" >&2
    exit 1
fi
if ! git remote get-url origin >/dev/null 2>&1; then
    git remote add origin "$remote"
fi
if [[ "$(git remote get-url --push --all origin)" != "$remote" || "$(git remote get-url origin)" != "$remote" ]]; then
    echo "origin 已指向其他地址，停止。" >&2
    exit 1
fi
if git rev-parse --verify HEAD >/dev/null 2>&1; then
    echo "本地已有提交，请核对历史后手动推送。" >&2
    exit 1
fi
if ! git diff --cached --quiet; then
    echo "存在已暂存的内容，停止。" >&2
    exit 1
fi
git add -- .gitignore README.md requirements.txt main.py \
    config/{tools,parameters,report}.json functions/*.py schemas/qc_summary.schema.json \
    report/{__init__,render}.py report/templates/report.html report/static/style.css \
    notebooks/01_test.ipynb tests/{__init__,test_qc}.py scripts/connect_github.sh
git diff --cached --check
git commit -m "Add ONT FASTQ QC pipeline, validated summaries and standalone reports"
git_gh push -u origin main
test "$(git rev-parse HEAD)" = "$(git_gh ls-remote origin refs/heads/main | cut -f1)"
git status --short --branch
