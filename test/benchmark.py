#!/usr/bin/env python3
"""Benchmark EPUB -> AZW3 converters on the lorem-ipsum test books.

By default this compares only like-for-like AZW3 outputs: ours vs Calibre.
KindleGen (.mobi joint MOBI7+KF8) and Kindle Previewer CLI (.kpf) are opt-in
separate tools because they do not produce AZW3 files.

Usage:
    python test/benchmark.py
    python test/benchmark.py --tools ours,calibre
    python test/benchmark.py --tools kindlegen
    python test/benchmark.py --books small,big --timeout 300
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOOKS_DIR = ROOT / "test" / "books"
DEFAULT_RESULTS_DIR = ROOT / "test" / "results"

CALIBRE_CANDIDATES = [
    Path("/mnt/c/Users/David/Downloads/Calibre/Calibre Portable/Calibre/ebook-convert.exe"),
    Path("/mnt/c/Program Files/Calibre2/ebook-convert.exe"),
]
KINDLEGEN_CANDIDATES = [
    Path("/mnt/c/Users/David/Documents/Scripts/kindlegen.exe"),
    Path("/mnt/c/Program Files/WindowsApps/KindlePreviewerApp_4.0.6.0_x64__ek06e0aw29nma/KindlePreviewerApp/resources/KFXGen/bin/kindlegen.exe"),
]
KP4_CLI_CANDIDATES = [
    Path("/mnt/c/Program Files/WindowsApps/KindlePreviewerApp_4.0.6.0_x64__ek06e0aw29nma/KindlePreviewerApp/KindlePreviewerCLI.exe"),
]


def is_windows_exe(path: Path) -> bool:
    return path.suffix.lower() == ".exe"


def win_path(path: Path) -> str:
    if os.name == "nt":
        return str(path)
    return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()


def tool_arg_path(path: Path, tool_path: Path) -> str:
    return win_path(path) if is_windows_exe(tool_path) else str(path)


def find_tool(explicit: str | None, candidates: list[Path]) -> Path | None:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
        found = shutil.which(explicit)
        return Path(found) if found else None
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def run_command(cmd: list[str], *, cwd: Path | None = None, timeout: int = 900) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return 124, output + f"\nTIMEOUT after {timeout}s"


def version_line(cmd: list[str], timeout: int = 20) -> str:
    try:
        rc, output = run_command(cmd, timeout=timeout)
    except Exception as exc:
        return f"unknown ({exc})"
    for line in output.splitlines():
        line = line.strip()
        if line and not set(line) <= {"*"}:
            return line
    return "unknown"


def human_size(n: int | None) -> str:
    if n is None:
        return "-"
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def discover_tools(args) -> dict[str, dict]:
    tools: dict[str, dict] = {}

    ours_py = ROOT / "epub_to_azw3.py"
    tools["ours"] = {
        "label": "ours (epub-to-azw3)",
        "path": Path(sys.executable),
        "run_path": Path(sys.executable),
        "version": subprocess.check_output(
            [sys.executable, str(ours_py), "--version"], text=True
        ).strip(),
    }

    calibre = find_tool(args.calibre, CALIBRE_CANDIDATES)
    if calibre:
        tools["calibre"] = {
            "label": "Calibre ebook-convert",
            "path": calibre,
            "run_path": calibre,
            "version": version_line([str(calibre), "--version"]),
        }

    kindlegen = find_tool(args.kindlegen, KINDLEGEN_CANDIDATES)
    if kindlegen:
        tools["kindlegen"] = {
            "label": "KindleGen",
            "path": kindlegen,
            "run_path": kindlegen,
            "version": version_line([str(kindlegen)]),
        }

    kp4 = find_tool(args.kindlepreviewer, KP4_CLI_CANDIDATES)
    if kp4:
        tools["kindlepreviewer"] = {
            "label": "Kindle Previewer CLI 4",
            "path": kp4,
            "run_path": kp4,
            "version": "Kindle Previewer 4.0.6",
        }

    return tools


def convert_with_tool(
    tool_name: str,
    tool: dict,
    book: Path,
    out_dir: Path,
    timeout: int,
) -> dict:
    exe = tool["run_path"]
    stem = book.stem
    out_file: Path | None = None
    cmd: list[str]
    run_cwd = None
    copied_input: Path | None = None

    if tool_name == "ours":
        out_file = out_dir / f"{stem}.ours.azw3"
        cmd = [
            str(exe),
            str(ROOT / "epub_to_azw3.py"),
            str(book),
            "-o",
            str(out_file),
        ]
    elif tool_name == "calibre":
        out_file = out_dir / f"{stem}.calibre.azw3"
        cmd = [
            str(exe),
            tool_arg_path(book, exe),
            tool_arg_path(out_file, exe),
        ]
    elif tool_name == "kindlegen":
        # kindlegen writes output next to the input file; copy the input to
        # the artifacts directory so all outputs stay together.
        copied_input = out_dir / book.name
        shutil.copy2(book, copied_input)
        out_file = out_dir / f"{stem}.kindlegen.mobi"
        cmd = [
            str(exe),
            tool_arg_path(copied_input, exe),
            "-o",
            out_file.name,
        ]
        run_cwd = out_dir
    elif tool_name == "kindlepreviewer":
        cmd = [
            str(exe),
            tool_arg_path(book, exe),
            "--convert",
            "--output",
            tool_arg_path(out_dir, exe),
            "--locale",
            "en",
        ]
    else:
        raise ValueError(f"Unknown tool: {tool_name}")

    if out_file and out_file.exists():
        out_file.unlink()
    if tool_name == "kindlepreviewer":
        for p in out_dir.rglob("*.kpf"):
            if p.name.startswith(stem):
                p.unlink()

    start = time.perf_counter()
    rc, output = run_command(cmd, cwd=run_cwd, timeout=timeout)
    elapsed = time.perf_counter() - start
    if copied_input is not None and copied_input.exists():
        copied_input.unlink()

    produced_files: list[Path] = []
    if tool_name == "kindlepreviewer":
        produced_files = [
            p
            for p in out_dir.rglob("*.kpf")
            if p.is_file() and p.name.startswith(stem)
        ]
        if produced_files:
            out_file = max(produced_files, key=lambda p: p.stat().st_size)
    elif out_file and out_file.exists():
        produced_files = [out_file]

    size = sum(p.stat().st_size for p in produced_files) if produced_files else None
    status = "OK" if produced_files else "FAILED"
    if rc != 0 and tool_name != "kindlegen":
        status = "FAILED" if not produced_files else f"OK (exit {rc})"
    if tool_name == "kindlegen" and produced_files:
        status = "OK" if rc == 0 else "OK (warnings)"
    if rc == 124:
        status = "TIMEOUT"

    return {
        "tool": tool_name,
        "label": tool["label"],
        "version": tool["version"],
        "book": book.name,
        "chapters": None,
        "input_size": book.stat().st_size,
        "time_s": round(elapsed, 3),
        "output_size": size,
        "output_file": str(out_file.relative_to(ROOT)) if out_file and out_file.exists() else None,
        "output_format": out_file.suffix.lstrip(".") if out_file else None,
        "returncode": rc,
        "status": status,
        "command": " ".join(cmd),
        "log_tail": "\n".join(output.strip().splitlines()[-5:]),
    }


def collect_environment() -> dict:
    env: dict[str, object] = {
        "collected_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cores": os.cpu_count(),
    }

    def read_text(path: str) -> str:
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    cpuinfo = read_text("/proc/cpuinfo")
    cpu_model = ""
    for line in cpuinfo.splitlines():
        if line.lower().startswith("model name"):
            cpu_model = line.split(":", 1)[1].strip()
            break
    env["cpu_model"] = cpu_model or platform.processor() or "unknown"

    meminfo = read_text("/proc/meminfo")
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    env["memory_gib"] = round(int(parts[1]) / 1024 / 1024, 2)
                except ValueError:
                    pass
            break

    uname = ""
    try:
        uname = subprocess.check_output(["uname", "-srm"], text=True).strip()
    except Exception:
        pass
    env["uname"] = uname
    kernel = read_text("/proc/version")
    env["wsl"] = "microsoft" in kernel.lower() or "wsl" in kernel.lower()
    env["kernel"] = kernel.strip()
    return env


def add_percentages(results: list[dict]) -> None:
    """Populate ours' time/size advantage percentages against every tool.

    Positive percentage = ours is better (faster / smaller) than the comparator.
    Formula: (comparator - ours) / comparator * 100.
    """
    by_book = {}
    for r in results:
        by_book.setdefault(r["book"], {})[r["tool"]] = r
    for r in results:
        ours = by_book.get(r["book"], {}).get("ours")
        r["time_advantage_pct"] = None
        r["size_advantage_pct"] = None
        if not ours or r is ours:
            continue
        if r.get("time_s") and ours.get("time_s") is not None:
            r["time_advantage_pct"] = round(
                (r["time_s"] - ours["time_s"]) / r["time_s"] * 100, 1
            )
        if r.get("output_size") and ours.get("output_size"):
            r["size_advantage_pct"] = round(
                (r["output_size"] - ours["output_size"]) / r["output_size"] * 100, 1
            )


def write_results(results: list[dict], results_dir: Path, environment: dict) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    add_percentages(results)
    (results_dir / "results.json").write_text(
        json.dumps({"environment": environment, "results": results}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    lines = ["# Converter benchmark results", "", "## Environment", ""]
    lines.append(f"- Collected: {environment.get('collected_at', 'unknown')}")
    lines.append(f"- OS / platform: {environment.get('platform', 'unknown')}")
    lines.append(f"- Kernel: {environment.get('uname', 'unknown')}")
    lines.append(f"- WSL: {'yes (Windows executables run through WSL interop)' if environment.get('wsl') else 'no'}")
    lines.append(f"- CPU: {environment.get('cpu_model', 'unknown')} ({environment.get('cores', '?')} logical cores visible)")
    lines.append(f"- Memory visible: {environment.get('memory_gib', '?')} GiB")
    lines.append(f"- Python: {environment.get('python', 'unknown')}")
    lines.append("")
    lines.append("## Direct comparison — AZW3 vs AZW3 (apples to apples)")
    lines.append("")
    lines.append("| Book | Input | Converter | Version | Time (s) | Output size | Ratio | Status |")
    lines.append("|---|---:|---|---|---:|---:|---:|---|")
    for r in results:
        if r["tool"] not in {"ours", "calibre"}:
            continue
        ratio = f"{r['output_size'] / r['input_size']:.2f}x" if r["output_size"] else "-"
        lines.append(
            "| {book} | {inp} | {label} | {version} | {time:.2f} | {out} | {ratio} | {status} |".format(
                book=r["book"],
                inp=human_size(r["input_size"]),
                label=r["label"],
                version=r["version"],
                time=r["time_s"],
                out=human_size(r["output_size"]),
                ratio=ratio,
                status=r["status"],
            )
        )

    reference = [r for r in results if r["tool"] not in {"ours", "calibre"}]
    if reference:
        lines.extend([
            "",
            "## Reference only — other formats (apples to oranges, NOT AZW3)",
            "",
            "These are included to show scale, but the formats are not equivalent:",
            "MOBI is a joint legacy MOBI7+KF8 container (often with source files),",
            "and KPF is Amazon's Enhanced Typesetting/preview package, not AZW3.",
            "",
            "| Book | Converter | Version | Format | Time (s) | Output size | Status | Ours time gain* | Ours size gain* |",
            "|---|---|---|---|---:|---:|---|---:|---:|",
        ])
        for r in reference:
            ratio = ""
            tg = (
                f"{r['time_advantage_pct']:+.1f}%"
                if r.get("time_advantage_pct") is not None
                else "-"
            )
            sg = (
                f"{r['size_advantage_pct']:+.1f}%"
                if r.get("size_advantage_pct") is not None
                else "-"
            )
            lines.append(
                "| {book} | {label} | {version} | {fmt} | {time:.2f} | {out} | {status} | {tg} | {sg} |".format(
                    book=r["book"],
                    label=r["label"],
                    version=r["version"],
                    fmt=(r["output_format"] or "-").upper(),
                    time=r["time_s"],
                    out=human_size(r["output_size"]),
                    status=r["status"],
                    tg=tg,
                    sg=sg,
                )
            )
        lines.extend([
            "",
            "* `Ours time/size gain` is calculated only for reference and is NOT a like-for-like format comparison:",
            "positive = ours is faster/smaller than the reference row, negative = ours is slower/larger.",
        ])

    lines.extend([
        "",
        "## Percentage comparison vs ours",
        "",
        "Positive = ours (epub-to-azw3) wins: less time and/or smaller file.",
        "Negative = our program loses against that tool.",
        "",
        "| Book | Comparator | Format | Ours time gain | Ours size gain | Like-for-like? |",
        "|---|---|---|---:|---:|---|",
    ])
    for r in results:
        if r["tool"] == "ours":
            continue
        comparable = "Yes (AZW3)" if r["tool"] == "calibre" else "No (apples to oranges)"
        tg = f"{r['time_advantage_pct']:+.1f}%" if r.get("time_advantage_pct") is not None else "-"
        sg = f"{r['size_advantage_pct']:+.1f}%" if r.get("size_advantage_pct") is not None else "-"
        lines.append(
            f"| {r['book']} | {r['label']} | {(r['output_format'] or '-').upper()} | {tg} | {sg} | {comparable} |"
        )

    lines.extend([
        "",
        "## Format notes",
        "",
        "- **AZW3**: ours (epub-to-azw3) and Calibre `ebook-convert` both produce reflowable KF8/AZW3 files; these rows are directly comparable.",
        "- **MOBI (KindleGen)**: KindleGen 2.9 writes a joint legacy MOBI7 + KF8 `.mobi` (and adds its source record by default). It is not an AZW3 output; its size is NOT comparable to AZW3. Treat as apples-to-oranges reference only.",
        "- **KPF (Kindle Previewer CLI)**: `KindlePreviewerCLI --convert` produces Amazon's KPF package (or MOBI when Enhanced Typesetting is unsupported), not AZW3; use it for preview/validation, not for size comparison. Treat as apples-to-oranges reference only.",
        "- Windows `.exe` tools run through WSL2 interop, so their wall times include process startup/interop overhead (noticeable on small books).",
        "",
        "Generated outputs are in `test/results/artifacts/`.",
    ])
    (results_dir / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark EPUB converters on lorem-ipsum test books.")
    parser.add_argument(
        "--books-dir",
        type=Path,
        default=DEFAULT_BOOKS_DIR,
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=DEFAULT_RESULTS_DIR,
    )
    parser.add_argument(
        "--books",
        default="small,medium,big,very_big",
        help="comma-separated book names without .epub (default: all four)",
    )
    parser.add_argument(
        "--tools",
        default="ours,calibre",
        help="comma-separated tools: ours,calibre (default, both AZW3) or opt-in kindlegen,kindlepreviewer",
    )
    parser.add_argument("--calibre", default=None, help="path to ebook-convert executable")
    parser.add_argument("--kindlegen", default=None, help="path to kindlegen executable")
    parser.add_argument("--kindlepreviewer", default=None, help="path to KindlePreviewerCLI.exe")
    parser.add_argument("--timeout", type=int, default=900, help="per-conversion timeout in seconds")
    parser.add_argument("--out-dir", type=Path, default=None, help="override artifacts directory")
    parser.add_argument(
        "--append",
        action="store_true",
        help="merge new rows into existing results.json/results.md (replace same tool+book)",
    )
    args = parser.parse_args()

    tools_all = discover_tools(args)
    tool_names = [t.strip() for t in args.tools.split(",") if t.strip()]
    missing = [name for name in tool_names if name not in tools_all]
    if missing:
        print(f"ERROR: tools not found: {', '.join(missing)}", file=sys.stderr)
        return 2

    book_names = [b.strip() for b in args.books.split(",") if b.strip()]
    books = [args.books_dir / f"{name}.epub" for name in book_names]
    missing_books = [str(p) for p in books if not p.exists()]
    if missing_books:
        print(f"ERROR: missing books: {', '.join(missing_books)}", file=sys.stderr)
        return 2

    artifacts_dir = args.out_dir or (args.results_dir / "artifacts")
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    environment = collect_environment()

    existing_results: list[dict] = []
    existing_env = environment
    old_json = args.results_dir / "results.json"
    if args.append and old_json.exists():
        try:
            old_data = json.loads(old_json.read_text(encoding="utf-8"))
            if isinstance(old_data, dict):
                existing_results = old_data.get("results", [])
                existing_env = old_data.get("environment", environment)
            elif isinstance(old_data, list):
                existing_results = old_data
        except Exception:
            existing_results = []

    results: list[dict] = []
    for book in books:
        for tool_name in tool_names:
            tool = tools_all[tool_name]
            print(f"Running {tool['label']} on {book.name} ...", flush=True)
            res = convert_with_tool(tool_name, tool, book, artifacts_dir, args.timeout)
            results.append(res)
            print(
                f"  -> {res['status']}: {res['time_s']:.2f}s, {human_size(res['output_size'])}"
                f" ({res['output_format'] or '-'})"
            )

    if args.append and existing_results:
        new_keys = {(r["tool"], r["book"]) for r in results}
        results = [r for r in existing_results if (r.get("tool"), r.get("book")) not in new_keys] + results
        environment = existing_env

    write_results(results, args.results_dir, environment)
    print()
    print((args.results_dir / "results.md").read_text(encoding="utf-8"))
    print(f"Results: {args.results_dir / 'results.md'}")
    print(f"Artifacts: {artifacts_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
