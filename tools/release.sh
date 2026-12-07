#!/usr/bin/env bash
# 一条命令发布：测试 → 打包 → 安装到 /Applications → 自检 → commit/push。
#
# 用法（在项目根目录或任意目录均可）：
#   ./tools/release.sh                       # 用默认提交说明
#   ./tools/release.sh "feat: 说明"           # 自定义提交说明
#
# 设计要点：
#   * 任一步失败立即退出，并打印「✗ 第 N 步失败：…」，不会带着半成品继续往下走。
#   * 幂等：可重复执行；无代码差异时只重新打包安装，不产生空提交。
#   * 安装用 ditto（保留签名与资源分支），不用 cp -R，也不用 sudo。
#   * 安装后自检：/Applications/ExifFrame.app/Contents/MacOS/ExifFrame --selftest
#     —— 该二进制支持 --selftest（见 main.py 的参数解析）；万一某天该参数被移除，
#     脚本会退到 --help（只验证「能起来不崩」），并在输出里写明实际用了哪条。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

COMMIT_MSG="${1:-chore: 重新打包发布}"
APP_SRC="dist/ExifFrame.app"
APP_DST="/Applications/ExifFrame.app"
APP_BIN="Contents/MacOS/ExifFrame"
BRANCH="main"

PY_LOG="$(mktemp "${TMPDIR:-/tmp}/exifframe-release-tests.XXXXXX")"
trap 'rm -f "$PY_LOG"' EXIT

step() { printf '\n==> 第 %s 步：%s\n' "$1" "$2"; }
die()  { printf '✗ 第 %s 步失败：%s\n' "$1" "$2" >&2; exit 1; }

# ---------------------------------------------------------------- 1. 前置检查
step 1 "前置检查"
TOPLEVEL="$(git rev-parse --show-toplevel 2>/dev/null)" || die 1 "当前目录不是 git 仓库：$ROOT"
[ "$TOPLEVEL" = "$ROOT" ] || die 1 "必须在仓库根运行（脚本根=${ROOT}，git 根=${TOPLEVEL}）"
[ -x ".venv/bin/python" ] || die 1 "缺少可执行解释器 .venv/bin/python"
command -v git >/dev/null 2>&1 || die 1 "找不到 git"
if [ ! -w /Applications ]; then
  echo "/Applications 不可写：请在终端手动授权或改用 ~/Applications" >&2
  die 1 "/Applications 不可写（脚本不会用 sudo）"
fi
echo "仓库：$ROOT"
echo "解释器：$ROOT/.venv/bin/python"

# ---------------------------------------------------------------- 2. 测试
step 2 "跑测试（unittest + run_tests.py）"
if ! QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -t . -q \
     >"$PY_LOG" 2>&1; then
  cat "$PY_LOG" >&2
  die 2 "unittest 未通过（见上方输出）"
fi
tail -3 "$PY_LOG"
TEST_COUNT="$(grep -oE 'Ran [0-9]+ tests?' "$PY_LOG" | grep -oE '[0-9]+' | head -1 || true)"
[ -n "${TEST_COUNT:-}" ] || TEST_COUNT="?"

if ! QT_QPA_PLATFORM=offscreen .venv/bin/python tools/run_tests.py; then
  die 2 "tools/run_tests.py 未通过（见上方输出）"
fi
echo "单元测试 $TEST_COUNT 项通过"

# ---------------------------------------------------------------- 3. 打包
step 3 "打包 .app"
.venv/bin/python tools/build_mac.py || die 3 "打包失败"
[ -d "$APP_SRC" ] || die 3 "未生成产物：$APP_SRC"

# ---------------------------------------------------------------- 4. 安装
step 4 "安装到 $APP_DST"
osascript -e 'tell application "ExifFrame" to quit' >/dev/null 2>&1 || true
sleep 1
rm -rf "$APP_DST" || die 4 "无法移除旧版本 $APP_DST"
ditto "$APP_SRC" "$APP_DST" || die 4 "ditto 安装失败"
xattr -cr "$APP_DST" || die 4 "xattr -cr 失败"

# ---------------------------------------------------------------- 5. 安装后自检
step 5 "安装后自检"
SELFTEST_CMD="$APP_DST/$APP_BIN --selftest"
set +e
QT_QPA_PLATFORM=offscreen "$APP_DST/$APP_BIN" --selftest
SELFTEST_RC=$?
set -e
if [ "$SELFTEST_RC" -eq 2 ]; then
  # 参数不被识别（argparse 退出码 2）：退到只验证「能起来不崩」
  SELFTEST_CMD="$APP_DST/$APP_BIN --help（--selftest 不被识别，退到 --help）"
  set +e
  QT_QPA_PLATFORM=offscreen "$APP_DST/$APP_BIN" --help >/dev/null 2>&1
  SELFTEST_RC=$?
  set -e
fi
[ "$SELFTEST_RC" -eq 0 ] || die 5 "自检退出码 ${SELFTEST_RC}：${SELFTEST_CMD}"
echo "自检通过（退出码 0）：$SELFTEST_CMD"

# ---------------------------------------------------------------- 6. Git
step 6 "提交并推送"
git add -A || die 6 "git add -A 失败"
COMMIT_HASH="$(git rev-parse --short HEAD)"
if git diff --cached --quiet; then
  echo "无代码变更，仅重新打包"
  COMMIT_NOTE="无代码变更，仅重新打包（HEAD 仍是 ${COMMIT_HASH}）"
else
  git commit -m "$COMMIT_MSG" || die 6 "git commit 失败"
  COMMIT_HASH="$(git rev-parse --short HEAD)"
  COMMIT_NOTE="新提交 ${COMMIT_HASH}：${COMMIT_MSG}"
  echo "$COMMIT_NOTE"
fi
if ! git push origin "$BRANCH"; then
  die 6 "git push origin $BRANCH 失败（本地提交已保留，未做 force）"
fi

# ---------------------------------------------------------------- 7. 摘要
step 7 "发布摘要"
printf '  测试数：%s 项单元测试 + run_tests.py 全流程通过\n' "$TEST_COUNT"
printf '  产物：  %s/%s\n' "$ROOT" "$APP_SRC"
printf '  安装：  %s\n' "$APP_DST"
printf '  自检：  退出码 %s（%s）\n' "$SELFTEST_RC" "$SELFTEST_CMD"
printf '  提交：  %s\n' "$COMMIT_NOTE"
printf '  push：  origin %s（git@github.com:mawy610/ExifFrame-mac.git）\n' "$BRANCH"
printf '\n完成。要打开应用：open "%s"\n' "$APP_DST"
