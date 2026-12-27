# WinAdapt

**Pasted a Unix command into Windows PowerShell and got `CommandNotFoundException`?**

WinAdapt is an agent skill and offline Python translator/auditor for Windows. It converts common Unix shell commands to PowerShell and audits `.sh` scripts for Unix-only constructs: bash shebangs, `rm`/`cp`/`ls`/`cat`/`grep`/`find`, `/home`/`/mnt`/`/tmp` paths, `/dev/null` redirects, `$VAR` environment variables, and destructive pipe-to-shell commands. It never executes the input.

## Try it locally

Run from the repository root with Python 3.9+. Only the standard library is required.

```sh
python skills/win-adapt/scripts/win_adapt.py convert "grep -rn 'loss' logs"
python skills/win-adapt/scripts/win_adapt.py convert --file demo/run.sh
python skills/win-adapt/scripts/win_adapt.py audit demo/run.sh --out demo/preview
```

Open `demo/preview/report.html` and `demo/preview/translated.ps1`. The synthetic demo script deliberately contains a bash shebang, `rm -rf`, `cp -r`, `ls -la`, `cat | head`, `grep`, `find`, `export` with `/home`, `$DATA_DIR`, `curl | bash`, and `chmod`. The audit reports **2 ERROR, 12 WARN**, exits with code 2, and the translator produces a reviewable PowerShell preview. Notes for `bash` and `chmod` go to stderr.

> The translation is static; always review before running. WinAdapt never executes the demo or your input.

## What it does

| Feature | Examples |
|---|---|
| Commands | `rm -rf` -> `Remove-Item -Recurse -Force`; `cp -r` -> `Copy-Item -Recurse`; `find`/`grep`/`head`/`tail` -> `Get-ChildItem`/`Select-String`/`Get-Content` |
| Paths | `/mnt/d/data` -> `D:\data`; `/home/user/x` -> `$HOME\x`; `/tmp/x` -> `$env:TEMP\x`; `/dev/null` -> `$null` |
| Env/export | `export DATA_DIR=/home/alice/data` -> `$env:DATA_DIR = "$HOME\data"`; `$DATA_DIR` -> `$env:DATA_DIR` |
| Pipelines/operators | pipelines preserved; `cat f | head -n 20` -> `Get-Content f | Select-Object -First 20`; `&&`/`;` become `;` |
| High-risk audit | `rm -rf`, `dd if=`, `mkfs`, `chmod 777`, `curl|wget ... | bash/sh` -> ERROR |

See [the rules reference](skills/win-adapt/references/rules.md).

## Use with an agent

Copy the whole `skills/win-adapt` directory into the agent's skill directory (`$CODEX_HOME/skills`, `~/.codex/skills`, or `.claude/skills`). Start a new session and try:

> Use $win-adapt to translate this bash command to PowerShell and flag anything unsafe or unsupported on Windows. Show the translation and caveats; do not execute it.

## Scope and limitations

- Offline, Python standard library only, no network; never executes input.
- Not a shell parser: functions, heredocs, loops, command substitution, and complex quoting need manual review.
- `chmod`, `sed`, `awk`, and unknown commands produce comments/notes instead of guesses.
- `&&`/`||` are simplified; test in your actual PowerShell version.
- Reports contain script text/paths; keep private reports local.

## License

MIT. The demo is synthetic and contains no private data.
