# 06 · 一条命令发布（release runbook）

## 什么时候用
任何**要落到本机 /Applications 并推到 GitHub** 的改动都走这条流水线：功能改完、UI 文案修完、内置模板加完，
不手动跑 build/拷 .app/commit/push —— 直接一条命令。

## 怎么用
```bash
cd /Users/weiyangma/Applications/ExifFrame-mac
./tools/release.sh "feat: 说明这次改了什么"    # 省略说明则用默认 chore: 重新打包发布
```
顺序：前置检查 → 测试（unittest + `tools/run_tests.py`）→ 打包 → 安装 → 自检 → commit/push → 摘要。
可重复执行：无代码差异时只重新打包安装，打印「无代码变更，仅重新打包」，不产生空提交。

## 每步失败看什么
| 步骤 | 现象 | 处理 |
| --- | --- | --- |
| 1 前置检查 | 「/Applications 不可写」 | 在「系统设置 → 隐私与安全性 → 完全磁盘访问」给终端授权，或改用 `~/Applications`（脚本不用 sudo） |
| 2 测试 | 用例名 + traceback | 读失败断言对应的模块；**改实现，别改断言** |
| 3 打包 | PyInstaller 报错、缺依赖 | `rm -rf build dist` 后重跑；依赖只装在 `.venv` |
| 4 安装 | ditto / xattr 报错 | 确认 ExifFrame 已退出（脚本会先 attempt quit）；权限问题回到步骤 1 |
| 5 自检 | 退出码非 0，看 `selftest.txt` | 字体/读写/渲染哪节挂了就修哪节；参数不被识别时会自动退到 `--help` |
| 6 Git | push 报错原样贴出 | 本地提交已保留；修 SSH/key/网络后 `git push origin main`，**不要 force** |

## 产物与位置
- 产物：`dist/ExifFrame.app`（脚本内已 ad-hoc `codesign --force --deep --sign -` + `xattr -cr`）
- 安装：`/Applications/ExifFrame.app`（用 `ditto` 保留签名与资源分支）
- 自检：`/Applications/ExifFrame.app/Contents/MacOS/ExifFrame --selftest`

## 版本号
`tools/build_mac.py:27` 的 `VERSION = "1.0.0"`；只发版时改它，日常提交不用动。

## 回滚
安装前把旧版留存即可：`cp -a /Applications/ExifFrame.app ~/Applications/ExifFrame.app.bak-$(date +%Y%m%d-%H%M)`
出问题时 `rm -rf /Applications/ExifFrame.app && mv <备份> /Applications/ExifFrame.app`；
代码回滚用 `git revert <hash>`（保留历史），再跑一次 `./tools/release.sh "revert: 回滚说明"` 把旧版装回去。

## 日常节奏
1. 改代码 → 2. `./tools/release.sh "…"` → 3. 看摘要里的测试数/自检码/commit hash → 4. `open /Applications/ExifFrame.app` 手点一遍关键路径。
