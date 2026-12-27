# WinAdapt · Windows 命令行适配

把 Linux/macOS 的命令或 `.sh` 脚本直接粘到 Windows PowerShell，结果报 `CommandNotFoundException`？

WinAdapt 是一个智能体 Skill 加离线 Python 翻译/审计工具：把常见 Unix 命令转成 PowerShell，并检查 `.sh` 脚本里的 Windows 不兼容写法（bash shebang、`rm`/`cp`/`ls`/`cat`/`grep`/`find`、`/home`/`/mnt`/`/tmp` 路径、`/dev/null` 重定向、`$VAR` 环境变量、`curl | bash` 等高风险命令）。它**从不执行**输入的命令或脚本。

## 一分钟体验

在项目根目录用 Python 3.9 或更高版本执行，无需第三方依赖。

```sh
python skills/win-adapt/scripts/win_adapt.py convert "grep -rn 'loss' logs"
python skills/win-adapt/scripts/win_adapt.py convert --file demo/run.sh
python skills/win-adapt/scripts/win_adapt.py audit demo/run.sh --out demo/preview
```

打开 `demo/preview/report.html` 和 `demo/preview/translated.ps1`。合成示例故意包含 bash shebang、`rm -rf`、`cp -r`、`ls -la`、`cat | head`、`grep`、`find`、带 `/home` 的 `export`、`$DATA_DIR`、`curl | bash` 和 `chmod`。检查结果为 **2 个 ERROR、12 个 WARN**，退出码为 2；翻译命令会输出一份可人工复核的 PowerShell 预览，`bash` 和 `chmod` 的提示写到 stderr。

> 翻译是静态文本转换，运行前请检查；WinAdapt 不会执行示例或你的输入。

## 功能

| 功能 | 示例 |
|---|---|
| 命令转换 | `rm -rf` -> `Remove-Item -Recurse -Force`；`cp -r` -> `Copy-Item -Recurse`；`find`/`grep`/`head`/`tail` -> `Get-ChildItem`/`Select-String`/`Get-Content` |
| 路径 | `/mnt/d/data` -> `D:\data`；`/home/user/x` -> `$HOME\x`；`/tmp/x` -> `$env:TEMP\x`；`/dev/null` -> `$null` |
| 环境变量 | `export DATA_DIR=/home/alice/data` -> `$env:DATA_DIR = "$HOME\data"`；`$DATA_DIR` -> `$env:DATA_DIR` |
| 管道/连接符 | 保留管道；`cat f | head -n 20` -> `Get-Content f | Select-Object -First 20`；`&&`/`;` 转为 `;` |
| 高风险检查 | `rm -rf`、`dd if=`、`mkfs`、`chmod 777`、`curl|wget ... | bash/sh` -> ERROR |

完整规则见 [规则说明](skills/win-adapt/references/rules.md)。

## 让智能体使用

把整个 `skills/win-adapt` 文件夹复制到智能体的 skill 目录（`$CODEX_HOME/skills`、`~/.codex/skills` 或 `.claude/skills`）。新开会话后试试：

> 用 $win-adapt 把这条 bash 命令转成 PowerShell，标出 Windows 上不支持或不安全的地方。先给我翻译和注意事项，不要执行。

## 范围与限制

- 离线、只用 Python 标准库、不联网；从不执行输入。
- 不是完整 shell 解析器：函数、heredoc、循环、命令替换、复杂引号需要人工复核。
- `chmod`、`sed`、`awk` 和未知命令只给注释/提示，不瞎猜。
- `&&`/`||` 会被简化；请在目标 PowerShell 版本中测试。
- 报告含脚本内容/路径，私有脚本请把报告留在本地。

## 许可证

MIT。示例数据全部为合成数据，不包含任何私有信息。
