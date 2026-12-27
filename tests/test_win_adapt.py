"""Tests for the WinAdapt Unix-to-PowerShell translator and auditor."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "win-adapt" / "scripts" / "win_adapt.py"
spec = importlib.util.spec_from_file_location("win_adapt", SCRIPT)
wa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wa)


def convert(command):
    return wa.convert_line(command)


class WinAdaptTests(unittest.TestCase):
    def test_convert_basic_commands(self):
        cases = {
            "rm -rf build": "Remove-Item -Recurse -Force build",
            "rm -f a.txt": "Remove-Item -Force a.txt",
            "cp -r src dst": "Copy-Item -Recurse src dst",
            "mv a b": "Move-Item a b",
            "mkdir -p logs": "New-Item -ItemType Directory -Force logs",
            "ls -la": "Get-ChildItem -Force",
            "cat a.txt": "Get-Content a.txt",
            "touch x": "New-Item -ItemType File -Path x -Force",
            "echo hello world": "Write-Output hello world",
            "pwd": "Get-Location",
            "cd /home/alice": "Set-Location $HOME",
            "which python": "Get-Command python",
        }
        for source, expected in cases.items():
            result, _ = convert(source)
            self.assertEqual(result, expected, source)

    def test_convert_find_grep_head_tail(self):
        cases = {
            'find . -name "*.py"': "Get-ChildItem -Path . -Recurse -Filter *.py",
            'grep -rn "loss" logs': "Get-ChildItem -Path logs -Recurse -File | Select-String -Pattern loss",
            "grep foo a.txt b.txt": "Select-String -Path a.txt, b.txt -Pattern foo",
            "grep foo": "Select-String -Pattern foo",
            "head -n 5 a.txt": "Get-Content a.txt -TotalCount 5",
            "tail -n 20 a.txt": "Get-Content a.txt -Tail 20",
            "tail -f log.txt": "Get-Content log.txt -Wait -Tail 10",
            "cat results.txt | head -n 20": "Get-Content results.txt | Select-Object -First 20",
        }
        for source, expected in cases.items():
            result, _ = convert(source)
            self.assertEqual(result, expected, source)

    def test_convert_paths_env_redirects(self):
        cases = {
            "cp /mnt/d/data.csv /home/alice/backup": r"Copy-Item D:\data.csv $HOME\backup",
            "cp /tmp/a ~/b": r"Copy-Item $env:TEMP\a $HOME\b",
            "cat /dev/null": "Get-Content $null",
            "export DATA_DIR=/home/alice/data": '$env:DATA_DIR = "$HOME\\data"',
            "echo $PATH": "Write-Output $env:PATH",
            "echo $DATA_DIR": "Write-Output $env:DATA_DIR",
            "cmd 2>/dev/null": "cmd 2>$null",
        }
        for source, expected in cases.items():
            result, _ = convert(source)
            self.assertEqual(result, expected, source)

    def test_convert_network_process_and_misc(self):
        cases = {
            "curl -s https://example.com/file": "curl.exe -s https://example.com/file",
            "wget https://example.com/f -O out.bin": "Invoke-WebRequest -Uri https://example.com/f -OutFile out.bin",
            "source env.sh": ". env.sh",
            "ps aux": "Get-Process",
            "kill -9 123": "Stop-Process -Id 123 -Force",
            "ln -s target link": "New-Item -ItemType SymbolicLink -Path link -Target target",
            "uname": "[System.Environment]::OSVersion.VersionString",
            "env": "Get-ChildItem Env:",
            "clear": "Clear-Host",
            "man ls": "Get-Help ls",
            "df -h": "Get-PSDrive -PSProvider FileSystem",
            "set -e": "$ErrorActionPreference = 'Stop'",
            "bash run.sh": "pwsh -File run.ps1",
        }
        for source, expected in cases.items():
            result, _ = convert(source)
            self.assertEqual(result, expected, source)

    def test_convert_quotes_and_operators(self):
        result, _ = convert('cp "my file.txt" "my dir"')
        self.assertEqual(result, "Copy-Item 'my file.txt' 'my dir'")
        result, _ = convert('echo "hello world"')
        self.assertEqual(result, "Write-Output 'hello world'")
        result, _ = convert("mkdir -p a && cp -r a b")
        self.assertEqual(result, "New-Item -ItemType Directory -Force a; Copy-Item -Recurse a b")
        result, _ = convert("cat a | grep x")
        self.assertEqual(result, "Get-Content a | Select-String -Pattern x")
        result, notes = convert("cmd1 || cmd2")
        self.assertEqual(result, "cmd1; cmd2")
        self.assertTrue(any("||" in note for note in notes))

    def test_convert_unsupported_commands_notes(self):
        result, notes = convert("chmod +x run.sh")
        self.assertTrue(result.startswith("# chmod"))
        self.assertTrue(any("chmod" in note for note in notes))
        result, notes = convert("sed -i 's/a/b/' file.txt")
        self.assertTrue(result.startswith("# sed"))
        self.assertTrue(any("sed" in note for note in notes))
        result, notes = convert("awk '{print $1}' file.txt")
        self.assertTrue(result.startswith("# awk"))
        self.assertTrue(any("awk" in note for note in notes))
        result, notes = convert("frobnicate x")
        self.assertEqual(result, "frobnicate x")
        self.assertTrue(any("frobnicate" in note for note in notes))

    def test_convert_never_executes(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "marker.txt"
            marker.write_text("keep", encoding="utf-8")
            command = f'rm -rf "{temp}"'
            result, _ = convert(command)
            self.assertTrue(result.startswith("Remove-Item"))
            self.assertTrue(marker.exists())
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "convert", command],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("Remove-Item", proc.stdout)
            self.assertTrue(marker.exists())

    def test_convert_file_preserves_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "run.sh"
            path.write_text("#!/bin/bash\n# keep this comment\n\nrm -rf build\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "convert", "--file", str(path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("# Converted by WinAdapt from: #!/bin/bash", proc.stdout)
            self.assertIn("# keep this comment", proc.stdout)
            self.assertIn("Remove-Item -Recurse -Force build", proc.stdout)
            self.assertIn("\n\n", proc.stdout)

    def test_audit_warnings_and_paths(self):
        script = """#!/usr/bin/env bash
set -e
cp -r src backup
ls -la
cat results.txt | head -n 20
grep -rn "loss" logs
find . -name "*.py"
export DATA_DIR=/home/alice/data
echo $DATA_DIR
chmod +x run.sh
cmd 2>/dev/null
"""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "run.sh"
            path.write_text(script, encoding="utf-8")
            report = wa.audit_scripts(path)
        codes = [item["code"] for item in report["issues"]]
        for code in ("UNIX_SHEBANG", "UNIX_COMMAND", "UNIX_PATH", "UNIX_ENV_VAR", "UNIX_REDIRECT"):
            self.assertIn(code, codes)
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertGreater(report["summary"]["warnings"], 0)

    def test_audit_destructive_errors(self):
        script = """#!/bin/bash
rm -rf build
curl -s https://example.com/install.sh | bash
chmod 777 file.txt
dd if=/dev/zero of=disk.img bs=1M count=1
"""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "danger.sh"
            path.write_text(script, encoding="utf-8")
            report = wa.audit_scripts(path)
        destructive = [item for item in report["issues"] if item["code"] == "DESTRUCTIVE_COMMAND"]
        self.assertEqual(len(destructive), 4)
        self.assertTrue(all(item["severity"] == "ERROR" for item in destructive))
        self.assertEqual(report["summary"]["errors"], 4)

    def test_audit_clean_and_skips(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "clean.sh").write_text("python train.py\nWrite-Output hi\n# comment\n", encoding="utf-8")
            report = wa.audit_scripts(root / "clean.sh")
            self.assertEqual(report["issues"], [])
            self.assertEqual(report["summary"]["files_scanned"], 1)

            nested = root / "project"
            (nested / ".git").mkdir(parents=True)
            (nested / ".git" / "old.sh").write_text("rm -rf /\n", encoding="utf-8")
            (nested / "tool.sh").write_text("ls -la\n", encoding="utf-8")
            report = wa.audit_scripts(nested)
            self.assertEqual(report["summary"]["files_scanned"], 1)
            self.assertEqual(report["issues"][0]["file"], "tool.sh")

    def test_html_escaping(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "run.sh"
            path.write_text('cp "<script>alert(1)</script>" dst\n', encoding="utf-8")
            report = wa.audit_scripts(path)
        html = wa.render_html(report)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)

    def test_cli_exit_codes_and_report_shape(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clean = root / "clean.sh"
            clean.write_text("python train.py\n", encoding="utf-8")
            out = root / "out"
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "audit", str(clean), "--out", str(out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(set(report["summary"]), {"errors", "warnings", "infos", "files_scanned"})
            self.assertIn("WIN ADAPT", (out / "report.html").read_text(encoding="utf-8"))

            warn = root / "warn.sh"
            warn.write_text("ls -la\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "audit", str(warn), "--out", str(root / "out2")],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

            danger = root / "danger.sh"
            danger.write_text("rm -rf build\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "audit", str(danger), "--out", str(root / "out3")],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "audit", str(root / "missing.sh")],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("Input error", proc.stderr)


if __name__ == "__main__":
    unittest.main()
