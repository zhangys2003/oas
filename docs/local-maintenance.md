# OAS 个人维护说明

个人维护分支为 `main`，远程仓库为 `origin`。Windows 运行包位于 GitHub Releases。它包含同版本 OAS 源码、Windows 工具链、离线依赖和配套的 OASX。解压到独立目录，双击 `Start-OAS.cmd`。首次启动会安装包内的 Python 依赖，随后启动后端并打开 OASX。本机连接地址为 `http://127.0.0.1:22288`。

- 个人仓库 [zhangys2003/oas](https://github.com/zhangys2003/oas)
- OAS 上游 [kongdr418/OnmyojiAutoScript](https://github.com/kongdr418/OnmyojiAutoScript/tree/mine)
- OASX 上游 [kongdr418/OASX](https://github.com/kongdr418/OASX/releases)
- 初始上游基线 `baseline/kongdr418-2026-11-26` 指向 `6c6e4cd19daef949526c105a58f2bb3af4816a8c`

## 提交个人修复

在 `main` 提交验证过的独立修复，再运行 `git push`。较大的修复可先建 `codex/` 分支。检查暂存差异，账号配置、登录数据、日志和截图留在本机。安装配置使用 `config/deploy.yaml`，它由环境或发行包提供。发行包启动脚本保存在 `deploy/windows-portable/Start-OAS.cmd`。

## 合入 kongdr418 的新版

在干净的工作区从当前维护主线建立更新分支。

```powershell
git fetch upstream mine
git log --oneline main..upstream/mine
git diff --stat main...upstream/mine
git switch -c codex/update-kongdr418 main
git merge upstream/mine
```

检查冲突和新旧配置兼容性，完成相关任务验证，再将更新分支合回 `main` 并推送到 `origin`。原始基线标签保留用于回溯。更新 OASX 时，从其发布页获取 Windows 包，验证与当前后端配套后再替换前端。内置自动更新默认关闭，变更通过受控的 Git 合并进入维护分支。

如果从私库重新克隆，补充上游地址即可继续按上面的流程更新。

```powershell
git remote add upstream https://github.com/kongdr418/OnmyojiAutoScript.git
git fetch upstream mine
```
