from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="独立的 INI/Lua 节点加载关系采集工具；无参数启动中文界面")
    commands = parser.add_subparsers(dest="command")
    collect = commands.add_parser("scan", help="只读检测单个 INI、Default 或其子目录")
    collect.add_argument("path")
    collect.add_argument("--out", required=True)
    export = commands.add_parser("export-tasks", help="导出未解析项 AI 任务包")
    export.add_argument("report")
    export.add_argument("--out", required=True)
    merge = commands.add_parser("import-ai", help="校验并导入 AI 分析")
    merge.add_argument("report")
    merge.add_argument("response")
    merge.add_argument("--out", required=True)
    commands.add_parser("models", help="从本机 Codex 读取可用模型")
    args = parser.parse_args()
    if not args.command:
        from .gui import run
        run()
        return
    from .gui import output_guard, home_dir
    from .report import export_tasks, response_ids, save_ai_response, save_report, sources_for
    from .scanner import scan
    if args.command == "scan":
        report, _ = scan(args.path, lambda message: print(message, flush=True))
        save_report(report, output_guard(args.out, report))
        print(json.dumps(report["summary"], ensure_ascii=False))
    elif args.command == "models":
        from .codex import find_codex, list_models
        print(json.dumps(list_models(find_codex(), home_dir()), ensure_ascii=False, indent=2))
    else:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        output = output_guard(args.out, report)
        if args.command == "export-tasks":
            ids = {record["id"] for record in report["records"] if record["status"] == "unresolved"}
            sources = sources_for(report, ids=ids)
            print(export_tasks(report, sources, output))
        else:
            response = json.loads(Path(args.response).read_text(encoding="utf-8-sig"))
            sources = sources_for(report, ids=response_ids(response))
            print(save_ai_response(report, sources, response, output,
                                   protect_snapshot=Path(args.report).resolve() == output / "scan.json"))


if __name__ == "__main__":
    main()
