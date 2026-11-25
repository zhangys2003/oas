# OAS 个人维护仓库

- 本机维护目录为 `E:\OAS\OnmyojiAutoScript`。先检查当前分支、Git 状态和已有改动。`main` 跟踪 `origin/main`，个人修复发布到 `zhangys2003/oas`。
- 上游为 `upstream` 的 `mine` 分支。引入新版前先检查上游变更，验证后合入。流程见 [个人维护说明](docs/local-maintenance.md)。
- 任务通过根目录 `script.py` 加载 `tasks/<任务名>/script_task.py`。配置登记在 `module/config/config_model.py`，菜单在 `module/config/config_menu.py`。图片识别改动对应的图片、规则 JSON 和生成的 `assets.py` 要一并核对。
- 账号实例配置、运行日志、截图、登录数据和本地备份留在本机。共享配置从模板生成。按改动验证，无需为文档变动启动游戏。
