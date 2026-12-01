"""Local Codex app-server integration; uses the CLI's existing provider/login."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time

from .report import INSTRUCTIONS, response_schema, task_payload


FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def find_codex():
    candidates = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/OpenAI/Codex/bin/codex.exe",
                  Path(os.environ.get("APPDATA", "")) / "npm/node_modules/@openai/codex/vendor/x86_64-pc-windows-msvc/codex/codex.exe"]
    return next((str(p) for p in candidates if p.is_file()), shutil.which("codex") or "")


class Client:
    def __init__(self, executable, cwd, cancelled=lambda: False, tool_handler=None):
        self.cancelled, self.tool_handler = cancelled, tool_handler
        self.serial = 0
        self.events = queue.Queue()
        self.proc = subprocess.Popen([executable, "app-server"], cwd=cwd, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", creationflags=FLAGS)
        self.errors = []
        def stdout():
            try:
                for line in self.proc.stdout:
                    try:
                        self.events.put(json.loads(line))
                    except ValueError:
                        pass
            finally:
                self.events.put(None)
        def stderr():
            for line in self.proc.stderr:
                self.errors.append(line)
                self.errors[:] = self.errors[-20:]
        threading.Thread(target=stdout, daemon=True).start()
        threading.Thread(target=stderr, daemon=True).start()
        try:
            self.rpc("initialize", {"clientInfo": {"name": "ui_dependency_tool", "title": "UI 节点依赖采集", "version": "1.0.0"}, "capabilities": {"experimentalApi": True}})
            self.send({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def send(self, obj):
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def read(self, deadline):
        while time.monotonic() < deadline:
            if self.cancelled():
                raise InterruptedError("AI 分析已取消")
            try:
                obj = self.events.get(timeout=min(.25, max(.01, deadline - time.monotonic())))
            except queue.Empty:
                continue
            if obj is None:
                raise RuntimeError("Codex 进程已退出。请检查本机 Codex 和 Token Hub 的登录状态。")
            if "method" in obj and "id" in obj:
                if obj["method"] == "item/tool/call" and self.tool_handler:
                    try:
                        text = json.dumps(self.tool_handler(obj.get("params", {})), ensure_ascii=False)
                        result = {"success": True, "contentItems": [{"type": "inputText", "text": text}]}
                    except (ValueError, OSError, KeyError, TypeError) as exc:
                        result = {"success": False, "contentItems": [{"type": "inputText", "text": str(exc)}]}
                    self.send({"id": obj["id"], "result": result})
                elif obj["method"].endswith("requestApproval"):
                    self.send({"id": obj["id"], "result": {"decision": "decline"}})
                else:
                    self.send({"id": obj["id"], "error": {"code": -32601, "message": "Only indexed source reads are available"}})
                continue
            return obj
        raise TimeoutError("Codex 请求超时，可稍后重试或导出任务包")

    def rpc(self, method, params, timeout=60):
        self.serial += 1
        ident = self.serial
        self.send({"id": ident, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            obj = self.read(deadline)
            if obj.get("id") == ident and "method" not in obj:
                if "error" in obj:
                    message = obj["error"].get("message", "协议错误")
                    raise RuntimeError(f"Codex {method}：{message}")
                return obj["result"]

    def close(self):
        if self.proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True, creationflags=FLAGS, timeout=10)
            else:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if stream:
                stream.close()


def list_models(executable, cwd, cancelled=lambda: False):
    client = Client(executable, cwd, cancelled)
    try:
        models, cursor = [], None
        for _ in range(20):
            response = client.rpc("model/list", {"includeHidden": False, "limit": 100, "cursor": cursor})
            for model in response.get("data", []):
                models.append({"id": model.get("model", model["id"]), "label": model.get("displayName", model["id"]),
                               "default": model.get("isDefault", False), "efforts": [e["reasoningEffort"] for e in model.get("supportedReasoningEfforts", [])],
                               "default_effort": model.get("defaultReasoningEffort", "")})
            cursor = response.get("nextCursor")
            if not cursor:
                return sorted(models, key=lambda m: not m["default"])
        raise RuntimeError("模型分页数量异常")
    finally:
        client.close()


def source_tools(sources, progress):
    def handler(params):
        name, args = params["tool"], params["arguments"]
        progress(f"AI 查阅源文件：{name}")
        if name == "read_source":
            path = args["file"]
            lines = sources.read(path, check_hash=True).splitlines()
            start = max(1, int(args["start_line"]))
            limit = min(160, max(1, int(args["limit"])))
            result, size = [], 0
            for i in range(start - 1, min(start - 1 + limit, len(lines))):
                size += len(lines[i])
                if size > 16000:
                    break
                result.append({"line": i + 1, "text": lines[i]})
            return {"file": path, "total_lines": len(lines), "lines": result, "next_line": start + len(result)}
        if name == "search_source":
            query_text, hint = args["text"], args["path_contains"]
            if not isinstance(query_text, str) or not 1 <= len(query_text) <= 200:
                raise ValueError("搜索词必须为 1..200 字符的普通文本")
            matches = []
            for item in sources.files.values():
                if hint.casefold() not in item["path"].casefold():
                    continue
                for i, line in enumerate(sources.read(item["path"], check_hash=True).splitlines(), 1):
                    if query_text in line:
                        matches.append({"file": item["path"], "line": i, "text": line[:500]})
                        if len(matches) >= 40:
                            return {"matches": matches, "truncated": True}
            return {"matches": matches, "truncated": False}
        if name == "ini_node":
            ini = sources.ini(args["file"])
            if not ini or args["node"] not in ini.sections:
                raise ValueError("INI 或分节不存在")
            sources.read(ini.path, check_hash=True)
            node = args["node"]
            return {"file": ini.path, "line": ini.lines[node], "node": node, "properties": ini.sections[node], "chain": ini.chain(node), "children": ini.children.get(node, [])}
        raise ValueError("未知源文件查询接口")
    return handler


def dynamic_tools():
    def spec(name, description, props):
        return {"type": "function", "name": name, "description": description,
                "inputSchema": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}
    string = {"type": "string"}
    return [spec("read_source", "读取已索引的 INI、Lua 或 ui/module_info.xml，保留准确行号。file 使用 ui/ 开头路径。", {"file": string, "start_line": {"type": "integer"}, "limit": {"type": "integer"}}),
            spec("search_source", "在已扫描文件中搜索普通文本，最多40个命中。用 path_contains 限定相关文件或目录；可为空。", {"text": string, "path_contains": string}),
            spec("ini_node", "查询指定 INI 分节的原始属性、父链及直接子节点。", {"file": string, "node": string})]


def analyze_batch(executable, model, effort, report, sources, ids, cwd, progress=lambda _: None, cancelled=lambda: False,
                  timeout=600, *, interface_ini=None, interface_context=None):
    dynamic_only = interface_ini is not None
    payload = task_payload(report, sources, ids, dynamic_only=dynamic_only)
    if len(payload["records"]) > 10:
        raise ValueError("每批最多 10 条，界面会自动分批")
    # The model can query the complete index via tools; do not resend thousands
    # of file hashes in every small batch.
    payload.pop("files", None)
    payload["indexed_file_count"] = len(report["files"])
    if dynamic_only:
        payload["analysis_ini"] = interface_ini
        payload["instructions"] += (
            "\n逐条分析这批动态加载和模板缓存，包括已有静态关系的调用。核对已有证据，并说明无法证明的上下文。"
            "analysis_ini 是用户选择的界面范围，不能当成宿主证据。为空时表示调用的界面归属尚未确定。"
        )
        if interface_context:
            payload["analysis_inis_by_record"] = interface_context
            payload["instructions"] += "\n共享调用按 analysis_inis_by_record 中列出的每个界面核对上下文。"
    for snippet in payload["snippets"]:
        for line in snippet["lines"]:
            if len(line["text"]) > 1500:
                line["text"] = line["text"][:1500] + " …（本行较长，请按需查询源文件）"
    # Retain CLI authentication/provider settings, but expose only the collector's read tools.
    inventory = subprocess.run([executable, "mcp", "list", "--json"], capture_output=True, encoding="utf-8", errors="replace", timeout=30, creationflags=FLAGS)
    if inventory.returncode:
        raise RuntimeError("无法查询 Codex 扩展配置；请检查 CLI 或导出任务包")
    configured = json.loads(inventory.stdout)
    conf = {"features.shell_tool": False, "features.multi_agent": False, "web_search": "disabled"}
    for feature in ("apps", "plugins", "browser_use", "browser_use_external", "computer_use", "in_app_browser", "in_app_local_automation", "image_generation", "workspace_dependencies", "hooks", "skill_search"):
        conf["features." + feature] = False
    for server in configured:
        conf[f"mcp_servers.{server['name']}"] = {"enabled": False, "command": "disabled-by-ui-dependency-tool"}
    client = Client(executable, cwd, cancelled, source_tools(sources, progress))
    try:
        params = {"cwd": str(cwd), "ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only", "config": conf,
                  "dynamicTools": dynamic_tools(), "developerInstructions": INSTRUCTIONS + "\n仅通过 read_source/search_source/ini_node 读取本机源文件。不要执行命令或修改文件。"}
        if model:
            params["model"] = model
        thread = client.rpc("thread/start", params)
        thread_id = thread["thread"]["id"]
        actual_model = thread.get("model", model)
        if model and actual_model != model:
            raise RuntimeError(f"Codex 返回了其他模型 {actual_model}，本批未发送；请选择可用模型后重试")
        turn = {"threadId": thread_id, "input": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "approvalPolicy": "never", "sandboxPolicy": {"type": "readOnly"}, "outputSchema": response_schema()}
        if model:
            turn["model"] = model
        if effort:
            turn["effort"] = effort
        unit = "动态加载记录" if dynamic_only else "未解析项"
        progress(f"Codex 正在分析 {len(payload['records'])} 条{unit}…")
        client.rpc("turn/start", turn)
        final_messages = []
        deadline = time.monotonic() + timeout
        while True:
            obj = client.read(deadline)
            method, params = obj.get("method"), obj.get("params", {})
            if method == "item/completed":
                item = params.get("item", {})
                if item.get("type") == "agentMessage":
                    final_messages.append(item.get("text", ""))
            elif method == "turn/completed":
                if params["turn"]["status"] != "completed":
                    raise RuntimeError("Codex 分析未完成，本批未回填：" + params["turn"]["status"])
                if not final_messages:
                    raise ValueError("Codex 没有返回分析结果")
                response = json.loads(final_messages[-1])
                response["provider_metadata"] = {"model": actual_model, "effort": effort or "CLI 默认"}
                if dynamic_only:
                    response["provider_metadata"]["analysis_ini"] = interface_ini
                    if interface_context:
                        response["provider_metadata"]["analysis_inis_by_record"] = interface_context
                return response
            elif method in ("model/rerouted", "model/reroute"):
                raise RuntimeError("Codex 报告了模型切换，本批未回填；请重新选择可用模型")
            elif method == "error" and not params.get("willRetry", False):
                raise RuntimeError("Codex 请求失败：" + params.get("error", {}).get("message", "未知错误"))
    finally:
        client.close()
