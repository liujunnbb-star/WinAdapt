# WinAdapt mapping rules

WinAdapt is a static translator/auditor. It never executes commands. Always review the
output; PowerShell 5.1 vs PowerShell 7 differences matter (`&&`/`||`, path handling,
aliases, encoding).

## Command mappings

| Unix | PowerShell |
|---|---|
| `rm -rf dir` | `Remove-Item -Recurse -Force dir` |
| `rm -f file` | `Remove-Item -Force file` |
| `cp -r src dst` | `Copy-Item -Recurse src dst` |
| `mv a b` | `Move-Item a b` |
| `mkdir -p d` | `New-Item -ItemType Directory -Force d` |
| `ls -la` | `Get-ChildItem -Force` |
| `cat file` | `Get-Content file` |
| `touch file` | `New-Item -ItemType File -Path file -Force` |
| `echo text` | `Write-Output text` |
| `pwd` | `Get-Location` |
| `cd dir` | `Set-Location dir` |
| `which cmd` | `Get-Command cmd` |
| `export VAR=value` | `$env:VAR = "value"` |
| `source file` | `. file` |
| `find . -name "*.py"` | `Get-ChildItem -Path . -Recurse -Filter *.py` |
| `grep -rn "pat" path` | `Get-ChildItem -Path path -Recurse -File | Select-String -Pattern pat` |
| `grep pat file1 file2` | `Select-String -Path file1, file2 -Pattern pat` |
| `head -n N file` | `Get-Content file -TotalCount N` |
| `tail -n N file` | `Get-Content file -Tail N` |
| `tail -f file` | `Get-Content file -Wait -Tail 10` |
| `curl ...` | `curl.exe ...` (keeps real curl flags) |
| `wget URL -O out` | `Invoke-WebRequest -Uri URL -OutFile out` |
| `ps aux` | `Get-Process` |
| `kill -9 PID` | `Stop-Process -Id PID -Force` |
| `ln -s target link` | `New-Item -ItemType SymbolicLink -Path link -Target target` |
| `uname` | `[System.Environment]::OSVersion.VersionString` |
| `env` | `Get-ChildItem Env:` |
| `clear` | `Clear-Host` |
| `man cmd` | `Get-Help cmd` |
| `df -h` | `Get-PSDrive -PSProvider FileSystem` |
| `set -e` | `$ErrorActionPreference = 'Stop'` |
| `bash script.sh` | `pwsh -File script.ps1` (assumes translated file) |
| `pipelines` | pipelines are preserved; `head`/`tail` without a file become `Select-Object -First/-Last N` |

No direct equivalent (returns a comment and a stderr note):

- `chmod` — use `icacls` or file properties.
- `sed`, `awk` — use PowerShell `-replace`, `Import-Csv`, or WSL.
- `sudo` — run PowerShell elevated if needed.
- Unknown commands are kept as-is with a note.

## Paths, env, redirection

- `/mnt/c/Users/...` -> `C:\Users\...`
- `/home/user/...` -> `$HOME\...` (uses the current user's home)
- `/tmp/...` -> `$env:TEMP\...`
- `~/...` -> `$HOME\...`
- `/dev/null` -> `$null`; `2>/dev/null` -> `2>$null`
- `$PATH` -> `$env:PATH`; `$USER` -> `$env:USERNAME`; `$DATA_DIR` -> `$env:DATA_DIR`
- `$HOME` and `$PWD` are kept (valid PowerShell automatic variables).

## Audit codes

| Code | Severity | Meaning |
|---|---|---|
| `DESTRUCTIVE_COMMAND` | ERROR | `rm -rf`/`rm -fr`, `dd if=`, `mkfs`, `chmod 777`, `curl`/`wget` piped to `bash`/`sh` |
| `UNIX_SHEBANG` | WARN | `#!/bin/bash`, `#!/bin/sh`, etc. |
| `UNIX_COMMAND` | WARN | Unix-style command (`rm`, `cp`, `ls`, `cat`, `grep`, `find`, `head`, `tail`, `export`, `source`, `chmod`, `sed`, `awk`, ...) |
| `UNIX_PATH` | WARN | `/mnt/...`, `/home/...`, `/tmp/...`, `/dev/null`, `~/...` |
| `UNIX_ENV_VAR` | WARN | `$NAME` other than `$HOME`/`$PWD` |
| `UNIX_REDIRECT` | WARN | redirect to `/dev/null` |

Skipped directories: `.git`, `node_modules`, `__pycache__`, `.venv`, `venv`, `.idea`, `.vscode`.
Only `.sh`, `.bash`, `.zsh` files are collected when auditing a directory.

## Limitations

- Not a shell parser: complex quoting, command substitution, heredocs, functions,
  `if`/`for` blocks, and `source`d scripts are not translated structurally.
- `&&`/`||` are simplified to `;` (with a note for `||`); `set -e` maps to
  `$ErrorActionPreference = 'Stop'` but only when recognized as `set -e`.
- Ambiguous logic and unknown commands need manual review; no runtime validation.
- Reports contain script text/paths; keep private reports local.
