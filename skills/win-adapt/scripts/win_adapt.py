"""WinAdapt | translate Unix shell commands to PowerShell and audit shell scripts.

Offline, Python 3.9+ standard library only. WinAdapt only prints translations and
reports; it never executes the input commands.
"""
import argparse
import json
import re
import shlex
import sys
from html import escape
from pathlib import Path

SEV_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}
UNIX_COMMANDS = {
    "rm", "cp", "mv", "mkdir", "ls", "cat", "grep", "find", "head", "tail",
    "touch", "export", "source", "chmod", "sed", "awk", "ln", "kill", "ps",
    "uname", "which", "wget", "env",
}
DESTRUCTIVE_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:rm\s+-[A-Za-z]*r[A-Za-z]*f|rm\s+-[A-Za-z]*f[A-Za-z]*r|"
    r"dd\s+if=|mkfs(?:\.\w+)?\s|chmod\s+777\s|"
    r"(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:bash|sh)\b)",
    re.IGNORECASE,
)
SHEBANG_RE = re.compile(r"^#!.*\b(?:bash|sh|zsh)\b")
COMMAND_RE = re.compile(
    r"(?:^|[;&|]\s*)(rm|cp|mv|mkdir|ls|cat|grep|find|head|tail|touch|export|source|"
    r"chmod|sed|awk|ln|kill|ps|uname|which|wget|env)\b"
)
PATH_RE = re.compile(r"/(?:mnt|home|tmp)/[^\s\"']*|/dev/null|~/[^\s\"']*")
ENV_RE = re.compile(r"\$([A-Z][A-Z0-9_]*)\b")
REDIRECT_RE = re.compile(r"(?:2?>|&>)\s*/dev/null")


def ps_quote(arg):
    if re.match(r"^(?:\d?>|&>|>|>>|<)", arg):
        return arg
    if arg in ("$null", "$HOME", "$PWD"):
        return arg
    if any(ch.isspace() for ch in arg):
        if arg.startswith(("$HOME", "$env:")):
            return '"' + arg.replace('"', '`"') + '"'
        return "'" + arg.replace("'", "''") + "'"
    if arg.startswith(("$HOME", "$env:", "$null", "$PWD")):
        return arg
    if re.fullmatch(r"[A-Za-z0-9_./:\\\-*]+", arg):
        return arg
    return "'" + arg.replace("'", "''") + "'"


def translate_path(arg):
    match = re.match(r"^/mnt/([A-Za-z])/(.*)$", arg)
    if match:
        return f"{match.group(1).upper()}:\\" + match.group(2).replace("/", "\\")
    match = re.match(r"^/home/[A-Za-z0-9._-]+/?(.*)$", arg)
    if match:
        rest = match.group(1).replace("/", "\\")
        return "$HOME" + ("\\" + rest if rest else "")
    match = re.match(r"^/tmp/?(.*)$", arg)
    if match:
        rest = match.group(1).replace("/", "\\")
        return "$env:TEMP" + ("\\" + rest if rest else "")
    if arg == "/dev/null":
        return "$null"
    if arg == "~":
        return "$HOME"
    if arg.startswith("~/"):
        return "$HOME\\" + arg[2:].replace("/", "\\")
    def env_repl(match):
        name = match.group(1)
        if name == "HOME":
            return "$HOME"
        if name == "PWD":
            return "$PWD"
        if name == "USER":
            return "$env:USERNAME"
        return "$env:" + name

    arg = re.sub(r"\$([A-Z][A-Z0-9_]*)\b", env_repl, arg)
    return arg


def ps_value(value):
    if "$" in value:
        return '"' + value.replace("`", "``").replace('"', '`"') + '"'
    return "'" + value.replace("'", "''") + "'"


def split_flags(args):
    flags = [a for a in args if a.startswith("-") and a != "-"]
    rest = [a for a in args if not (a.startswith("-") and a != "-")]
    return flags, rest


def flag_letters(flags):
    return "".join(flag.lstrip("-") for flag in flags)


def translate_command(tokens):
    """Return (powershell, notes). tokens is a shlex-split command."""
    notes = []
    if not tokens:
        return "", notes
    cmd = tokens[0]
    args = tokens[1:]
    if cmd == "sudo":
        notes.append("sudo is not available on Windows; run PowerShell elevated if needed.")
        if not args:
            return "", notes
        cmd, args = args[0], args[1:]

    if cmd == "rm":
        flags, rest = split_flags(args)
        letters = flag_letters(flags)
        ps_flags = []
        if "r" in letters or "R" in letters:
            ps_flags.append("-Recurse")
        if "f" in letters:
            ps_flags.append("-Force")
        targets = [ps_quote(translate_path(a)) for a in rest]
        return " ".join(["Remove-Item"] + ps_flags + targets), notes
    if cmd == "cp":
        flags, rest = split_flags(args)
        letters = flag_letters(flags)
        ps_flags = []
        if "r" in letters or "R" in letters:
            ps_flags.append("-Recurse")
        if "f" in letters:
            ps_flags.append("-Force")
        return " ".join(["Copy-Item"] + ps_flags + [ps_quote(translate_path(a)) for a in rest]), notes
    if cmd == "mv":
        _, rest = split_flags(args)
        return " ".join(["Move-Item"] + [ps_quote(translate_path(a)) for a in rest]), notes
    if cmd == "mkdir":
        flags, rest = split_flags(args)
        ps_flags = ["-Force"] if "p" in flag_letters(flags) else []
        return " ".join(["New-Item", "-ItemType", "Directory"] + ps_flags + [ps_quote(translate_path(a)) for a in rest]), notes
    if cmd == "ls":
        flags, rest = split_flags(args)
        ps_flags = ["-Force"] if "a" in flag_letters(flags) else []
        return " ".join(["Get-ChildItem"] + ps_flags + [ps_quote(translate_path(a)) for a in rest]), notes
    if cmd == "cat":
        _, rest = split_flags(args)
        return " ".join(["Get-Content"] + [ps_quote(translate_path(a)) for a in rest]), notes
    if cmd == "grep":
        flags, rest = split_flags(args)
        letters = flag_letters(flags)
        if not rest:
            return "# grep needs a pattern", notes
        pattern = ps_quote(translate_path(rest[0]))
        paths = [ps_quote(translate_path(a)) for a in rest[1:]] or ["."]
        if "r" in letters or "R" in letters:
            path_arg = paths[0] if len(paths) == 1 else "(" + ", ".join(paths) + ")"
            return f"Get-ChildItem -Path {path_arg} -Recurse -File | Select-String -Pattern {pattern}", notes
        if len(rest) == 1:
            return f"Select-String -Pattern {pattern}", notes
        return f"Select-String -Path {', '.join(paths)} -Pattern {pattern}", notes
    if cmd == "find":
        path_arg = "."
        pattern = None
        kind = None
        index = 0
        while index < len(args):
            arg = args[index]
            if arg == "-name" and index + 1 < len(args):
                pattern = args[index + 1]
                index += 2
                continue
            if arg == "-type" and index + 1 < len(args):
                kind = args[index + 1]
                index += 2
                continue
            if arg.startswith("-"):
                notes.append(f"find option '{arg}' was not translated; review manually.")
                index += 1
                continue
            if path_arg == ".":
                path_arg = arg
            index += 1
        parts = ["Get-ChildItem", "-Path", ps_quote(translate_path(path_arg)), "-Recurse"]
        if kind == "f":
            parts.append("-File")
        elif kind == "d":
            parts.append("-Directory")
        if pattern:
            parts += ["-Filter", ps_quote(pattern)]
        return " ".join(parts), notes
    if cmd in ("head", "tail"):
        count = 10
        follow = False
        rest = []
        index = 0
        while index < len(args):
            arg = args[index]
            if arg == "-n" and index + 1 < len(args):
                count = args[index + 1]
                index += 2
                continue
            if re.fullmatch(r"-\d+", arg):
                count = arg[1:]
                index += 1
                continue
            if arg == "-f":
                follow = True
                index += 1
                continue
            rest.append(arg)
            index += 1
        files = [ps_quote(translate_path(a)) for a in rest]
        if cmd == "head":
            if files:
                return f"Get-Content {', '.join(files)} -TotalCount {count}", notes
            return f"Select-Object -First {count}", notes
        if follow:
            return f"Get-Content {', '.join(files) or '.'} -Wait -Tail {count}", notes
        if files:
            return f"Get-Content {', '.join(files)} -Tail {count}", notes
        return f"Select-Object -Last {count}", notes
    if cmd == "touch":
        _, rest = split_flags(args)
        return " ".join(["New-Item", "-ItemType", "File", "-Path"] + [ps_quote(translate_path(a)) for a in rest] + ["-Force"]), notes
    if cmd == "echo":
        return "Write-Output " + " ".join(ps_quote(translate_path(a)) for a in args), notes
    if cmd == "pwd":
        return "Get-Location", notes
    if cmd == "cd":
        return "Set-Location " + " ".join(ps_quote(translate_path(a)) for a in args), notes
    if cmd == "which":
        return "Get-Command " + " ".join(ps_quote(translate_path(a)) for a in args), notes
    if cmd == "export":
        assignments = []
        for arg in args:
            if "=" in arg:
                name, value = arg.split("=", 1)
                value = translate_path(value)
                assignments.append(f"$env:{name} = {ps_value(value)}")
            else:
                notes.append(f"export without '=' was skipped: {arg}")
        return "; ".join(assignments), notes
    if cmd == "source":
        return ". " + " ".join(ps_quote(translate_path(a)) for a in args), notes
    if cmd == "curl":
        return "curl.exe " + " ".join(ps_quote(translate_path(a)) for a in args), notes
    if cmd == "wget":
        if not args:
            return "# wget needs a URL", notes
        url = ps_quote(translate_path(args[0]))
        out_file = None
        if "-O" in args:
            pos = args.index("-O")
            if pos + 1 < len(args):
                out_file = ps_quote(translate_path(args[pos + 1]))
        command = f"Invoke-WebRequest -Uri {url}"
        if out_file:
            command += f" -OutFile {out_file}"
        return command, notes
    if cmd == "ps":
        _, rest = split_flags(args)
        return "Get-Process " + " ".join(ps_quote(a) for a in rest if a != "aux"), notes
    if cmd == "kill":
        flags, rest = split_flags(args)
        force = "-Force" if "9" in flag_letters(flags) else ""
        ids = [a for a in rest if a.isdigit()]
        return " ".join(["Stop-Process", "-Id"] + ids + ([force] if force else [])), notes
    if cmd == "ln":
        if "-s" in args:
            rest = [a for a in args if a != "-s"]
            if len(rest) >= 2:
                target, link = ps_quote(translate_path(rest[0])), ps_quote(translate_path(rest[1]))
                return f"New-Item -ItemType SymbolicLink -Path {link} -Target {target}", notes
        notes.append("ln without -s has no direct equivalent; review manually.")
        return "# " + " ".join(tokens), notes
    if cmd == "chmod":
        notes.append("chmod is not directly applicable on Windows; use icacls or file properties.")
        return "# chmod: use icacls or file properties on Windows", notes
    if cmd in ("sed", "awk"):
        notes.append(f"{cmd} has no built-in PowerShell equivalent; consider -replace / Import-Csv or WSL.")
        return f"# {cmd}: no built-in equivalent; consider -replace / Import-Csv or WSL", notes
    if cmd == "uname":
        return "[System.Environment]::OSVersion.VersionString", notes
    if cmd == "env":
        return "Get-ChildItem Env:", notes
    if cmd == "clear":
        return "Clear-Host", notes
    if cmd == "man":
        return "Get-Help " + " ".join(ps_quote(a) for a in args), notes
    if cmd == "df":
        return "Get-PSDrive -PSProvider FileSystem", notes
    if cmd == "set":
        if "-e" in args:
            return "$ErrorActionPreference = 'Stop'", notes
        if "-x" in args:
            return "Set-PSDebug -Trace 1", notes
        return "# set " + " ".join(args), notes
    if cmd in ("bash", "sh") and args and not args[0].startswith("-"):
        target = args[0]
        if target.endswith((".sh", ".bash")):
            target = target[:-len(Path(target).suffix)] + ".ps1"
        notes.append("assumed the translated script is saved with a .ps1 extension.")
        return "pwsh -File " + ps_quote(translate_path(target)), notes
    notes.append(f"no built-in mapping for '{cmd}'; review manually.")
    translated = [cmd] + [ps_quote(translate_path(a)) for a in args]
    return " ".join(translated), notes


def split_top(text, separators):
    parts = []
    buffer = []
    quote = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            buffer.append(char)
            if char == quote and (index == 0 or text[index - 1] != "\\"):
                quote = None
            index += 1
            continue
        if char in "'\"":
            quote = char
            buffer.append(char)
            index += 1
            continue
        matched = next((sep for sep in separators if text.startswith(sep, index)), None)
        if matched:
            parts.append("".join(buffer).strip())
            buffer = []
            index += len(matched)
            continue
        buffer.append(char)
        index += 1
    parts.append("".join(buffer).strip())
    return parts


def translate_segment(segment, notes):
    cleaned = REDIRECT_RE.sub(lambda m: "2>$null" if m.group(0).startswith("2") else ">$null", segment.strip())
    try:
        lexer = shlex.shlex(cleaned, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.escape = ""
        tokens = list(lexer)
    except ValueError as error:
        notes.append(f"could not parse segment ({error}); kept as-is.")
        return cleaned
    if not tokens:
        return ""
    tokens = [translate_path(token) for token in tokens]
    powershell, local_notes = translate_command(tokens)
    notes.extend(local_notes)
    return powershell.strip()


def convert_line(line):
    stripped = line.strip()
    if not stripped:
        return "", []
    notes = []
    if stripped.startswith("#!"):
        return "# Converted by WinAdapt from: " + stripped, []
    if stripped.startswith("#"):
        return line, []
    statements = split_top(stripped, ["&&", "||", ";"])
    if len(statements) > 1 and "||" in stripped:
        notes.append("'||' conditional logic was simplified to ';'; review manually.")
    converted_statements = []
    for statement in statements:
        if not statement:
            continue
        if statement in ("&&", "||", ";"):
            continue
        pipeline = split_top(statement, ["|"])
        converted_pipeline = []
        for part in pipeline:
            if not part:
                continue
            converted_pipeline.append(translate_segment(part, notes))
        converted_statements.append(" | ".join(converted_pipeline))
    return "; ".join(converted_statements), notes


def render_html(report):
    def h(value):
        return escape(str(value), quote=True)
    s = report["summary"]
    head = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WinAdapt · Audit</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:5vw 4vw;max-width:1120px;font:15px/1.55 system-ui,sans-serif;color:#1e2a2d;background:#faf8f2}
header{font:bold 13px/1.2 ui-monospace,Consolas,monospace;letter-spacing:2.4px;color:#0b6158}
h1{font:normal clamp(30px,5vw,50px) Georgia,serif;margin:18px 0 6px}p,small{color:#58686b}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:22px 0}
.card{background:#fff;border:1px solid #e2ded2;border-radius:10px;padding:14px 16px}
.card b{display:block;font:700 28px/1.1 Georgia,serif;margin-bottom:4px}
.card span{font:600 11px/1.3 ui-monospace,Consolas,monospace;letter-spacing:1.2px;color:#6a787a}
.card.ERROR b{color:#b23a2a}.card.WARN b{color:#9a6a00}
section{margin:30px 0}h2{font:normal 24px/1.2 Georgia,serif;margin:0 0 12px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2ded2;font-size:14px}
th,td{padding:10px 12px;border-bottom:1px solid #ece8dc;text-align:left;vertical-align:top}
th{background:#f1eee4;font:600 11px/1.3 ui-monospace,Consolas,monospace;letter-spacing:1px;text-transform:uppercase;color:#526265}
.badge{display:inline-block;padding:2px 7px;border-radius:999px;font:700 11px/1.4 ui-monospace,Consolas,monospace}
.badge.ERROR{background:#f7dfd9;color:#9c2f20}.badge.WARN{background:#f6ecd0;color:#7c5600}
pre{margin:6px 0 0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;color:#4c5c5f}
code,pre{font-family:ui-monospace,Consolas,monospace}
.note{background:#fff;border-left:3px solid #0b6158;padding:12px 16px;margin:18px 0;color:#4c5c5f}
.table-wrap{overflow-x:auto}@media(max-width:760px){th,td{padding:8px;font-size:13px}}</style>
<header>◩ &nbsp; WIN ADAPT &nbsp; / &nbsp; AUDIT</header><h1>Will this shell script run on Windows?</h1>
<p>Scanned <b>""" + str(s["files_scanned"]) + """</b> script(s). WinAdapt never executes input commands.
Use the <code>convert</code> command to preview PowerShell translations.</p>"""
    cards = '<div class="cards">'
    cards += f'<div class="card ERROR"><b>{s["errors"]}</b><span>ERROR</span></div>'
    cards += f'<div class="card WARN"><b>{s["warnings"]}</b><span>WARN</span></div>'
    cards += f'<div class="card"><b>{s["files_scanned"]}</b><span>FILES SCANNED</span></div>'
    cards += "</div>"
    rows = []
    for item in report["issues"]:
        suggestion = f'<pre>{h(item["suggestion"])}</pre>' if item.get("suggestion") else ""
        rows.append(
            f'<tr><td><span class="badge {h(item["severity"])}">{h(item["severity"])}</span></td>'
            f'<td><code>{h(item["code"])}</code></td><td>{h(item["file"])}:{item["line"]}</td>'
            f'<td>{h(item["message"])}{suggestion}</td><td>{h(item["hint"])}</td></tr>'
        )
    issues_html = ('<section><h2>Issues</h2><div class="table-wrap"><table><thead><tr>'
                   '<th>Severity</th><th>Code</th><th>Location</th><th>Finding / suggested PowerShell</th>'
                   '<th>Suggested action</th></tr></thead><tbody>'
                   + ("".join(rows) or '<tr><td colspan="5">No Unix-specific constructs found.</td></tr>')
                   + "</tbody></table></div></section>")
    tail = """<div class="note">Static text audit only. PowerShell behavior depends on version
(Windows PowerShell 5.1 vs PowerShell 7); review translations before running, especially
destructive commands. Reports contain script text—keep private scripts local.
<br><br>仅做静态文本检查。PowerShell 5.1 与 PowerShell 7 行为可能不同；运行前请检查翻译结果，
尤其是破坏性命令。报告含脚本内容，私有脚本请留在本地。</div></html>"""
    return head + cards + issues_html + tail


def collect_scripts(path):
    path = Path(path)
    if not path.exists():
        raise ValueError(f"path not found: {path}")
    if path.is_file():
        return [path]
    scripts = []
    for candidate in sorted(path.rglob("*")):
        if candidate.is_file() and candidate.suffix.lower() in (".sh", ".bash", ".zsh"):
            if any(part in SKIP_DIRS for part in candidate.relative_to(path).parts[:-1]):
                continue
            scripts.append(candidate)
    if not scripts:
        raise ValueError(f"no .sh/.bash/.zsh files found in {path}")
    return scripts


def audit_scripts(path):
    scripts = collect_scripts(path)
    issues = []
    for script in scripts:
        source = script.name if path.is_file() else script.relative_to(path).as_posix()
        lines = script.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        for line_no, raw in enumerate(lines, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            if SHEBANG_RE.match(stripped):
                issues.append({
                    "severity": "WARN", "code": "UNIX_SHEBANG", "file": source, "line": line_no,
                    "message": f"Unix shebang: {stripped}",
                    "suggestion": "# use a PowerShell script (.ps1) or run with pwsh -File",
                    "hint": "PowerShell ignores the Unix shebang; port the script to .ps1.",
                })
                continue
            if stripped.startswith("#"):
                continue
            converted, notes = convert_line(stripped)
            destructive = bool(DESTRUCTIVE_RE.search(stripped))
            if destructive:
                issues.append({
                    "severity": "ERROR", "code": "DESTRUCTIVE_COMMAND", "file": source, "line": line_no,
                    "message": "high-risk Unix command (rm -rf / dd / mkfs / chmod 777 / curl|bash)",
                    "suggestion": converted,
                    "hint": "Review manually; never run an untrusted pipe-to-shell or recursive force delete.",
                })
                continue
            found_commands = []
            for match in COMMAND_RE.finditer(stripped):
                name = match.group(1)
                if name not in found_commands:
                    found_commands.append(name)
            for name in found_commands:
                issues.append({
                    "severity": "WARN", "code": "UNIX_COMMAND", "file": source, "line": line_no,
                    "message": f"Unix-style command '{name}'",
                    "suggestion": converted,
                    "hint": "Use the PowerShell equivalent shown above, or run the original in WSL/Git Bash.",
                })
            paths = PATH_RE.findall(stripped)
            if paths:
                issues.append({
                    "severity": "WARN", "code": "UNIX_PATH", "file": source, "line": line_no,
                    "message": "Unix-style path(s): " + ", ".join(dict.fromkeys(paths)),
                    "suggestion": converted,
                    "hint": "Use Windows paths (C:\\...), $HOME, or $env:TEMP.",
                })
            envs = [name for name in ENV_RE.findall(stripped) if name not in ("HOME", "PWD")]
            if envs:
                issues.append({
                    "severity": "WARN", "code": "UNIX_ENV_VAR", "file": source, "line": line_no,
                    "message": "Unix-style environment variable(s): " + ", ".join(dict.fromkeys("$" + e for e in envs)),
                    "suggestion": converted,
                    "hint": "Use $env:NAME in PowerShell.",
                })
            if REDIRECT_RE.search(stripped):
                issues.append({
                    "severity": "WARN", "code": "UNIX_REDIRECT", "file": source, "line": line_no,
                    "message": "redirect to /dev/null",
                    "suggestion": converted,
                    "hint": "Use 2>$null or >$null.",
                })
    issues.sort(key=lambda item: (item["file"], item["line"], SEV_ORDER[item["severity"]], item["code"]))
    counts = {sev: sum(1 for item in issues if item["severity"] == sev) for sev in SEV_ORDER}
    return {
        "summary": {
            "errors": counts["ERROR"], "warnings": counts["WARN"], "infos": counts["INFO"],
            "files_scanned": len(scripts),
        },
        "issues": issues,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    conv = sub.add_parser("convert", help="translate Unix commands to PowerShell (does not execute)")
    conv.add_argument("text", nargs="*")
    conv.add_argument("--file", type=Path)
    audit_p = sub.add_parser("audit", help="audit shell scripts for Windows compatibility")
    audit_p.add_argument("path", type=Path)
    audit_p.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)
    try:
        if args.command == "convert":
            if args.file is not None:
                if not args.file.exists() or not args.file.is_file():
                    raise ValueError(f"script not found: {args.file}")
                output = []
                for line in args.file.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                    converted, notes = convert_line(line)
                    output.append(converted)
                    for note in notes:
                        print(f"# NOTE: {note}", file=sys.stderr)
                print("\n".join(output))
                return 0
            if not args.text:
                raise ValueError("provide a command string or --file")
            command = " ".join(args.text)
            converted, notes = convert_line(command)
            for note in notes:
                print(f"# NOTE: {note}", file=sys.stderr)
            print(converted)
            return 0
        report = audit_scripts(args.path)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.out / "report.html").write_text(render_html(report), encoding="utf-8")
        s = report["summary"]
        print(f"ERROR {s['errors']}  WARN {s['warnings']}  FILES {s['files_scanned']}")
        for item in report["issues"]:
            print(f"  {item['severity']:<5} {item['code']} {item['file']}:{item['line']} — {item['message']}")
        if s["errors"]:
            return 2
        if s["warnings"]:
            return 1
        return 0
    except (OSError, ValueError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
