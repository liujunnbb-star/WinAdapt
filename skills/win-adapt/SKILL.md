---
name: win-adapt
description: "Translate Unix/macOS shell commands and scripts into PowerShell equivalents for Windows and audit shell scripts for Unix-only constructs: bash shebangs, rm/cp/mv/ls/cat/grep/find/head/tail/export/source/chmod/sed/awk, /mnt/c and /home paths, /dev/null redirects, and $VAR environment variables. Use for Windows 命令行适配、bash 转 PowerShell、脚本移植、Windows 运行脚本、命令行不兼容排查, Unix to PowerShell translation or shell script Windows audit."
---

# WinAdapt

Translate Unix-style commands to PowerShell and flag Windows-incompatible constructs. WinAdapt **never executes** the input commands or scripts.

1. Identify the shell command or script file and the target PowerShell (Windows PowerShell 5.1 or PowerShell 7+). Prefer PowerShell 7 (`pwsh`) for `&&`/`||` and cross-platform paths.
2. Translate a single command or a whole script to preview PowerShell:

   ```sh
   python "<skill>/scripts/win_adapt.py" convert "grep -rn 'loss' logs"
   python "<skill>/scripts/win_adapt.py" convert --file run.sh
   ```

   Notes (unknown commands, `chmod`, `sed`/`awk`, simplified `||`, quote assumptions) go to stderr. The converted text goes to stdout so it can be saved to a `.ps1` file.
3. Audit a script or folder for Windows compatibility:

   ```sh
   python "<skill>/scripts/win_adapt.py" audit path/to/script.sh --out "<report-dir>"
   ```

   Exit codes: `0` no findings, `1` WARN findings, `2` ERROR findings (destructive Unix commands) or invalid input.
4. Treat ERROR `DESTRUCTIVE_COMMAND` findings (`rm -rf`, `dd if=`, `mkfs`, `chmod 777`, `curl|wget ... | bash/sh`) as high-risk: review manually, never run an untrusted pipe-to-shell, and prefer PowerShell equivalents with explicit paths.
5. Review the translation before running. Check quoted arguments, wildcard behavior, `$env:` expansion, pipeline behavior, and commands with no direct equivalent (`chmod`, `sed`, `awk`, `sudo`, `bash`). Do not silently change command semantics or run destructive commands to test them.
6. Report in the user's language: per-file findings, suggested PowerShell, notes/caveats, and what was not verified (actual runtime, installed modules, PowerShell version). Keep reports local.

See [the rules reference](references/rules.md) for mappings and limitations.
