#!/usr/bin/env bash
# 一键把 eprj3-doctor 推送到你的 GitHub 仓库
# 用法：bash push_to_github.sh https://github.com/<你的用户名>/eprj3-doctor.git
set -euo pipefail

REPO_URL="${1:-}"
if [ -z "$REPO_URL" ]; then
  echo "用法: bash push_to_github.sh https://github.com/<用户名>/eprj3-doctor.git"
  exit 1
fi

echo "=== [1/4] 确认当前分支与 commit ==="
git branch -M main
git log --oneline --reverse

echo "=== [2/4] 配置 remote ==="
if git remote get-url origin >/dev/null 2>&1; then
  echo "origin 已存在，更新为 $REPO_URL"
  git remote set-url origin "$REPO_URL"
else
  git remote add origin "$REPO_URL"
fi
git remote -v

echo "=== [3/4] 推送到 GitHub main ==="
echo "（首次推送会弹出 Git Credential Manager，请登录你的 GitHub 账号）"
git push -u origin main

echo "=== [4/4] 验证推送结果 ==="
git status -sb
echo "远程跟踪分支:"
git rev-parse --abbrev-ref --symbolic-full-name @{u}
echo ""
echo "推送完成！仓库地址: ${REPO_URL%.git}"
echo "记得回赛事页面提交这个仓库链接。"
