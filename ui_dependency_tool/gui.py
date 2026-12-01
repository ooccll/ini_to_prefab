from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .codex import analyze_batch, find_codex, list_models
from .incremental import scan_path
from .report import dynamic_load_groups, export_tasks, load_report, response_ids, save_ai_response, save_report, sources_for, write_json
from .scanner import scan


def home_dir():
    if getattr(sys, "frozen", False):
        directory = Path(sys.executable).parent
        return directory.parent if directory.name == "dist" and (directory.parent / "start.cmd").is_file() else directory
    return Path(__file__).resolve().parent


def output_guard(path, report):
    path = Path(path).resolve()
    ui = Path(report["ui_root"]).resolve()
    if path.is_relative_to(ui):
        raise ValueError("输出目录不能放进客户端 ui 源目录，请选择工具 output 目录或其他目录。")
    return path


def read_saved_report(path):
    report = load_report(path)
    return report, None, output_guard(path.parent, report)


def analysis_ini_label(path):
    return path.split("/", 3)[-1] if path else "归属待确认的脚本"


def host_label(relation):
    ini = relation.get("host_ini", "").removeprefix("ui/Config/Default/")
    node = relation.get("host_node", "")
    return " / ".join(part for part in (ini, node) if part)


def template_label(relation):
    ini = relation.get("target_ini", "").removeprefix("ui/Config/Default/")
    section = relation.get("target_node", "")
    if not section:
        candidates = relation.get("target_candidates", [])
        if candidates:
            section = "候选 " + "、".join(candidates[:2])
            if len(candidates) > 2:
                section += f" 等 {len(candidates)} 项"
        elif relation.get("target_prefix"):
            section = f"前缀 {relation['target_prefix']}"
    return " / ".join(part for part in (ini, section) if part)


def ai_review_detail(review):
    suggested = review.get("status") == "suggested"
    title = "AI 建议（待复核）" if suggested else "AI 未能确定关系"
    provider = review.get("provider")
    lines = [f"{title} · {provider}" if provider else title]
    evidence = {}
    for relation in review.get("relations", []) if suggested else []:
        lines.extend((f"宿主：{host_label(relation)}", f"挂载路径：{relation.get('host_path', '')}",
                      f"模板：{template_label(relation)}"))
        for item in relation.get("evidence", []):
            evidence.setdefault(item["file"], set()).add(item["line"])
    if review.get("explanation"):
        lines.append(review["explanation"])
    for path, numbers in evidence.items():
        lines.append(f"证据：{path}:{'、'.join(map(str, sorted(numbers)))}")
    return "\n".join(lines)


class App:
    def __init__(self, root):
        self.root = root
        root.title("UI 节点加载关系采集工具")
        root.geometry("1320x860")
        root.minsize(1000, 680)
        self.report, self.sources, self.models = None, None, []
        self.events, self.cancel = queue.Queue(), threading.Event()
        self.busy = False
        self.worker = None
        directory = home_dir()
        self.default_output = self.output = directory / "output"
        self.settings_path = directory / "settings.json"
        try:
            settings = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            settings = {}
        self.path = tk.StringVar(value=settings.get("default_root", "G:/HD/sword3-products/client/ui/Config/Default"))
        self.exe = tk.StringVar(value=settings.get("codex", find_codex()))
        self.model = tk.StringVar(value="CLI 默认模型")
        self.effort = tk.StringVar(value="默认")
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="全部")
        self.status = tk.StringVar(value="选择单个 INI、Default 目录或其子目录，然后开始扫描。")
        self.counts = tk.StringVar(value="静态扫描不调用 AI；AI 分析由你单独启动。")
        self.buttons = []
        self.build()
        root.after(100, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.restore_report()

    def button(self, parent, text, command, **pack):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(**pack)
        self.buttons.append(button)
        return button

    def build(self):
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        self.root.option_add("*Font", ("Microsoft YaHei UI", 10))
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)
        source = ttk.LabelFrame(main, text="1. 静态扫描", padding=8)
        source.pack(fill="x")
        ttk.Entry(source, textvariable=self.path).pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.button(source, "选择目录", self.browse, side="left", padx=3)
        self.button(source, "选择单个 INI", self.browse_ini, side="left", padx=3)
        self.button(source, "开始扫描", self.scan, side="left", padx=3)
        self.button(source, "打开已有结果", self.open_report, side="left", padx=3)
        ai = ttk.LabelFrame(main, text="2. 可选 AI 分析 · 复用本机 Codex 登录配置", padding=8)
        ai.pack(fill="x", pady=8)
        first = ttk.Frame(ai)
        first.pack(fill="x")
        ttk.Label(first, text="Codex 程序").pack(side="left")
        ttk.Entry(first, textvariable=self.exe).pack(side="left", fill="x", expand=True, padx=8)
        self.button(first, "选择程序", self.browse_exe, side="left", padx=3)
        self.button(first, "读取可用模型", self.refresh_models, side="left", padx=3)
        second = ttk.Frame(ai)
        second.pack(fill="x", pady=(8, 0))
        ttk.Label(second, text="模型").pack(side="left")
        self.model_box = ttk.Combobox(second, textvariable=self.model, state="readonly", values=["CLI 默认模型"], width=34)
        self.model_box.pack(side="left", padx=8)
        self.model_box.bind("<<ComboboxSelected>>", self.model_changed)
        ttk.Label(second, text="推理强度").pack(side="left")
        self.effort_box = ttk.Combobox(second, textvariable=self.effort, state="readonly", values=["默认"], width=10)
        self.effort_box.pack(side="left", padx=8)
        actions = ttk.Frame(ai)
        actions.pack(fill="x", pady=(7, 0))
        self.button(actions, "AI 分析选中项", self.analyze_selected, side="left", padx=3)
        self.button(actions, "按 INI 分析", self.analyze, side="left", padx=3)
        self.button(actions, "导出 AI 任务包", self.export_tasks, side="left", padx=3)
        self.button(actions, "导入 AI 结果", self.import_ai, side="left", padx=3)
        ttk.Label(actions, text="可选中未解析行或多个 INI，每批最多 5 条。", wraplength=280).pack(side="left", padx=8)
        toolbar = ttk.Frame(main)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(toolbar, text="显示").pack(side="left")
        box = ttk.Combobox(toolbar, state="readonly", textvariable=self.filter, values=["全部", "未解析", "AI 待复核", "INI 声明引用", "模板缓存"], width=15)
        box.pack(side="left", padx=8)
        box.bind("<<ComboboxSelected>>", lambda _: self.populate())
        ttk.Label(toolbar, text="搜索").pack(side="left")
        search = ttk.Entry(toolbar, textvariable=self.search, width=30)
        search.pack(side="left", padx=8)
        search.bind("<Return>", lambda _: self.populate())
        self.button(toolbar, "筛选", self.populate, side="left", padx=3)
        self.button(toolbar, "保存／导出结果", self.export, side="right", padx=3)
        self.button(toolbar, "查看扫描告警", self.show_warnings, side="right", padx=3)
        ttk.Label(main, textvariable=self.counts).pack(anchor="w", pady=(0, 5))
        pane = ttk.Panedwindow(main, orient="vertical")
        pane.pack(fill="both", expand=True)
        table_frame = ttk.Frame(pane)
        pane.add(table_frame, weight=3)
        columns = ("status", "method", "host", "target", "source")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")
        for name, title, width in zip(columns, ("状态", "加载方式", "宿主／挂载节点", "模板 INI／分节", "证据位置"), (140, 185, 330, 340, 220)):
            self.table.heading(name, text=title)
            self.table.column(name, width=width, minwidth=75)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.table.bind("<<TreeviewSelect>>", self.detail)
        self.table.bind("<Control-a>", self.select_all)
        details = ttk.Frame(pane)
        pane.add(details, weight=2)
        ttk.Label(details, text="选中一行查看表达式、关系、未解析原因及 AI 证据；Ctrl+A 全选当前筛选结果。").pack(anchor="w")
        self.details = tk.Text(details, wrap="word", height=11, font=("Consolas", 10))
        self.details.pack(fill="both", expand=True)
        self.set_detail("静态结果、AI 建议和原始调用证据分别保存。所有扫描均为只读。")
        footer = ttk.Frame(main)
        footer.pack(fill="x", pady=(8, 0))
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=110)
        self.progress.pack(side="left", padx=(0, 8))
        ttk.Label(footer, textvariable=self.status).pack(side="left", fill="x", expand=True)
        self.stop = ttk.Button(footer, text="取消当前任务", command=self.cancel.set, state="disabled")
        self.stop.pack(side="right")

    def set_detail(self, text):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def launch(self, operation, callback):
        if self.busy:
            return
        self.busy = True
        self.cancel.clear()
        for button in self.buttons:
            button.configure(state="disabled")
        self.stop.configure(state="normal")
        self.progress.start(12)
        def worker():
            try:
                result = operation(lambda text: self.events.put(("progress", text)))
                self.events.put(("done", (callback, result)))
            except Exception as exc:
                self.events.put(("failed", exc))
        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "progress":
                    self.status.set(value)
                    continue
                self.busy = False
                self.progress.stop()
                for button in self.buttons:
                    button.configure(state="normal")
                self.stop.configure(state="disabled")
                if kind == "failed":
                    self.status.set(str(value))
                    if self.report:
                        self.populate()
                    if not isinstance(value, InterruptedError):
                        messagebox.showerror("任务未完成", str(value), parent=self.root)
                else:
                    callback, result = value
                    callback(result)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def browse(self):
        path = filedialog.askdirectory(title="选择 Default、其子目录或所属客户端目录", initialdir=self.path.get() or None)
        if path:
            self.path.set(path)

    def browse_ini(self):
        path = filedialog.askopenfilename(title='选择要检测的 INI 界面', filetypes=[('INI 界面', '*.ini')])
        if path:
            self.path.set(path)

    def browse_exe(self):
        path = filedialog.askopenfilename(title="选择 codex.exe", filetypes=[("Codex", "*.exe"), ("所有文件", "*")])
        if path:
            self.exe.set(path)

    def scan(self):
        path = self.path.get()
        def operation(progress):
            report, sources = scan(path, progress, self.cancel.is_set)
            if self.cancel.is_set():
                raise InterruptedError("扫描已取消")
            output = output_guard(self.default_output, report)
            save_report(report, output, incremental=True)
            return report, sources, output
        self.launch(operation, self.scanned)

    def scanned(self, result, message="已保存"):
        if result is None:
            return
        self.report, self.sources, self.output = result
        self.path.set(scan_path(self.report))
        self.set_detail("")
        self.populate()
        self.status.set(f"{message}：{self.output}")
        self.save_settings()

    def restore_report(self):
        output = self.default_output
        if not output.is_dir():
            return

        def operation(progress):
            path = output / "scan.json"
            try:
                return read_saved_report(path)
            except FileNotFoundError:
                pass

            for directory in sorted(output.iterdir(), reverse=True):
                if not re.fullmatch(r"[0-9]{8}-[0-9]{6}", directory.name) or not directory.is_dir():
                    continue
                try:
                    report, _, _ = read_saved_report(directory / "scan.json")
                except (OSError, ValueError):
                    continue
                save_report(report, output_guard(output, report), if_missing=True)
                return read_saved_report(path)
            return None

        self.launch(operation, lambda result: self.scanned(result, "已恢复结果"))

    def open_report(self):
        path = filedialog.askopenfilename(title="打开 scan.json", filetypes=[("扫描结果", "*.json")])
        if path:
            self.launch(lambda progress: read_saved_report(Path(path)), lambda result: self.scanned(result, "已打开结果"))

    def filtered(self):
        if not self.report:
            return []
        query = self.search.get().strip().casefold()
        mode = self.filter.get()
        return [r for r in self.report["records"] if (not query or query in json.dumps(r, ensure_ascii=False).casefold())
                and (mode != "未解析" or r["status"] == "unresolved")
                and (mode != "AI 待复核" or r.get("ai_reviews"))
                and (mode != "INI 声明引用" or r["kind"] == "ini_reference")
                and (mode != "模板缓存" or r["kind"] == "template_cache")]

    def populate(self):
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        for record in self.filtered():
            relations = record["relations"]
            resolved = record["status"] == "resolved"
            state = "已解析" if resolved else "未解析"
            reviews = record.get("ai_reviews", [])
            if reviews:
                state = "已解析 · AI 待复核" if resolved else "AI 待复核"
            hosts = dict.fromkeys(host_label(relation) for relation in relations)
            host = " | ".join(label for label in hosts if label)
            if not host and not resolved:
                suggestions = dict.fromkeys(relation.get("host_node") for review in reversed(reviews)
                                            if review.get("status") == "suggested"
                                            for relation in review.get("relations", []))
                host = " | ".join(label for label in suggestions if label)
                if host:
                    host = "AI 建议：" + host
            if not host:
                host = record["receiver_expression"] + "（未定位）"
            targets = [template_label(relation) for relation in relations]
            target = " | ".join(dict.fromkeys(label for label in targets if label))
            self.table.insert("", "end", iid=record["id"], values=(state, record["method"], host, target, f"{Path(record['file']).name}:{record['line']}"))
        if selected:
            remaining = [ident for ident in selected if self.table.exists(ident)]
            if remaining:
                self.table.selection_set(remaining)
                self.table.see(remaining[0])
                self.detail()
            else:
                self.set_detail("")
        if self.report:
            counts = self.report["summary"]
            self.counts.set(f"加载／缓存入口 {counts['records']}  ·  静态已解析 {counts['resolved']}  ·  未解析 {counts['unresolved']}  ·  已有 AI 记录 {counts['ai_suggestions']}  ·  告警 {counts['warnings']}  ·  当前显示 {len(self.table.get_children())}")

    def select_all(self, _):
        self.table.selection_set(self.table.get_children())
        return "break"

    def detail(self, _=None):
        selected = self.table.selection()
        if not self.report or not selected:
            return
        record = next(r for r in self.report["records"] if r["id"] == selected[0])
        state = "已解析" if record["status"] == "resolved" else "未解析"
        header = f"已选中 {len(selected)} 条\n{record['file']}:{record['line']}\n静态状态：{state}"
        reviews = [ai_review_detail(review) for review in reversed(record.get("ai_reviews", []))]
        self.set_detail("\n\n".join([header, *reviews, json.dumps(record, ensure_ascii=False, indent=2)]))

    def chosen(self, fallback=False):
        selected = set(self.table.selection())
        if not self.report:
            return []
        if fallback and not selected:
            return [r["id"] for r in self.filtered() if r["status"] == "unresolved"]
        return [r["id"] for r in self.report["records"] if r["status"] == "unresolved" and r["id"] in selected]

    def refresh_models(self):
        executable = self.exe.get()
        self.launch(lambda progress: list_models(executable, home_dir(), self.cancel.is_set), self.models_ready)

    def models_ready(self, models):
        self.models = models
        labels = ["CLI 默认模型"] + [m["label"] + " · " + m["id"] for m in models]
        self.model_box.configure(values=labels)
        self.model.set(labels[0])
        self.model_changed()
        self.status.set(f"已从本机 Codex 读取 {len(models)} 个可用模型")
        self.save_settings()

    def selected_model(self):
        return next((m for m in self.models if self.model.get() == m["label"] + " · " + m["id"]), None)

    def model_changed(self, _=None):
        model = self.selected_model()
        self.effort_box.configure(values=["默认"] + (model["efforts"] if model else []))
        self.effort.set("默认")

    def analyze_selected(self):
        ids = self.chosen()
        if not ids:
            messagebox.showinfo("选择未解析项", "请先选中表格中需要 AI 分析的未解析项。", parent=self.root)
            return
        self.run_analysis({None: ids})

    def analyze(self):
        groups = dynamic_load_groups(self.report) if self.report else {}
        if not groups:
            messagebox.showinfo("没有动态加载", "当前扫描结果中没有动态加载记录。", parent=self.root)
            return
        self.pick_analysis_ini(groups)

    def pick_analysis_ini(self, groups):
        window = tk.Toplevel(self.root)
        window.title("选择要分析的 INI")
        window.transient(self.root)
        window.geometry("680x420")
        window.minsize(480, 300)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(1, weight=1)

        ttk.Label(frame, text="搜索 INI").grid(row=0, column=0, padx=(0, 8))
        query = tk.StringVar(master=window)
        entry = ttk.Entry(frame, textvariable=query)
        entry.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0, 8))
        table = ttk.Treeview(frame, columns=("ini", "loads"), show="headings", selectmode="extended")
        table.heading("ini", text="INI 路径")
        table.heading("loads", text="动态加载条数")
        table.column("ini", minwidth=250)
        table.column("loads", width=120, anchor="center", stretch=False)
        table.grid(row=1, column=0, columnspan=2, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        scroll.grid(row=1, column=2, sticky="ns")
        table.configure(yscrollcommand=scroll.set)

        paths = {str(index): path for index, path in enumerate(groups)}
        selected = set(paths) if len(paths) == 1 else set()

        def analyze_selection():
            sync_selection()
            if selected:
                chosen = {path: groups[path] for row, path in paths.items() if row in selected}
                window.destroy()
                self.analyze_inis(chosen)

        actions = ttk.Frame(frame)
        actions.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Label(actions, text="Ctrl 或 Shift 多选").pack(side="left")
        selection_count = tk.StringVar(master=window)
        ttk.Label(actions, textvariable=selection_count).pack(side="left", padx=12)
        confirm = ttk.Button(actions, text="分析", command=analyze_selection, state="disabled")
        confirm.pack(side="right")
        ttk.Button(actions, text="取消", command=window.destroy).pack(side="right", padx=(0, 8))

        def update_confirm():
            selection_count.set(f"已选 {len(selected)} 项")
            confirm.configure(state="normal" if selected else "disabled")

        def sync_selection(_=None):
            # Keep choices that are currently hidden by the search.
            selected.difference_update(table.get_children())
            selected.update(table.selection())
            update_confirm()

        def refresh(*_):
            sync_selection()
            table.delete(*table.get_children())
            text = query.get().strip().replace("\\", "/").casefold()
            for row_id, path in paths.items():
                label = analysis_ini_label(path)
                if text in (path or label).casefold():
                    table.insert("", "end", iid=row_id, values=(label, len(groups[path])))
            table.selection_set([row for row in table.get_children() if row in selected])

        def select_visible(_):
            table.selection_add(table.get_children())
            return "break"

        query.trace_add("write", refresh)
        table.bind("<<TreeviewSelect>>", sync_selection)
        table.bind("<Control-a>", select_visible)
        window.bind("<Return>", lambda _: analyze_selection())
        window.bind("<Escape>", lambda _: window.destroy())
        refresh()
        window.grab_set()
        entry.focus_set()
        return window

    def analyze_inis(self, groups):
        self.run_analysis(groups)

    def run_analysis(self, groups):
        # None is the table selection. An empty string is a group of Lua calls with no known INI.
        executable = self.exe.get()
        model = self.selected_model()
        model_id = model["id"] if model else ""
        effort = "" if self.effort.get() == "默认" else self.effort.get()
        output, report = self.output, self.report
        seen = set()
        batches = []
        scopes = {}
        for ini, ids in groups.items():
            for ident in ids:
                scopes.setdefault(ident, []).append(ini)
            unique = [ident for ident in ids if ident not in seen]
            seen.update(unique)
            batches.extend((ini, unique[index:index + 5]) for index in range(0, len(unique), 5))

        def operation(progress):
            sources = sources_for(report, ids=seen, inis=[ini for ini in groups if ini])
            run = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            for index, (ini, batch) in enumerate(batches, 1):
                if self.cancel.is_set():
                    raise InterruptedError("AI 分析已取消，已完成的批次保留在结果中")
                label = "选中项" if ini is None else analysis_ini_label(ini)
                progress(f"{label} · AI 批次 {index}/{len(batches)}")
                context = {ident: scopes[ident] for ident in batch if len(scopes[ident]) > 1}
                response = analyze_batch(executable, model_id, effort, report, sources, batch, home_dir(),
                                         progress, self.cancel.is_set, interface_ini=ini, interface_context=context)
                write_json(output / f"ai-response-{run}-{index}.json", response)
                provider = response.get("provider_metadata", {}).get("model") or model_id or "Codex CLI 默认模型"
                save_ai_response(report, sources, response, output, provider, set(batch), dynamic_only=ini is not None,
                                 protect_snapshot=output == self.default_output.resolve())
            return len(seen)
        self.launch(operation, lambda count: (self.populate(), self.status.set(f"AI 已处理 {count} 条，建议待复核")))

    def export(self):
        if not self.report:
            return
        directory = filedialog.askdirectory(title="选择结果导出目录", initialdir=str(self.output))
        if directory:
            try:
                save_report(self.report, output_guard(directory, self.report))
                self.status.set("已导出扫描结果及 conversion-manifest.json，可交给 INI 转 Prefab")
            except Exception as exc:
                messagebox.showerror("导出失败", str(exc))

    def export_tasks(self):
        ids = self.chosen(fallback=True)
        if not ids:
            messagebox.showinfo("没有任务", "当前选择或筛选范围内没有未解析项。")
            return
        directory = filedialog.askdirectory(title=f"导出 {len(ids)} 条 AI 任务（未选中行时使用当前筛选范围）", initialdir=str(self.output))
        if not directory:
            return
        report = self.report
        def operation(progress):
            sources = sources_for(report, ids=ids)
            return export_tasks(report, sources, output_guard(Path(directory) / "ai-tasks", report), ids)
        self.launch(operation, lambda count: self.status.set(f"已导出 {count} 条任务，可交给外部 AI 分析后导入 response.json"))

    def import_ai(self):
        if not self.report:
            return
        path = filedialog.askopenfilename(title="导入 AI 的 response.json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        report = self.report
        def operation(progress):
            response = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            sources = sources_for(report, ids=response_ids(response))
            return save_ai_response(report, sources, response, self.output,
                                    protect_snapshot=self.output == self.default_output.resolve())
        self.launch(operation, lambda count: (self.populate(), self.status.set(f"已导入 {count} 条 AI 分析，建议待复核")))

    def show_warnings(self):
        if self.report:
            self.set_detail(json.dumps({"扫描范围": self.report["scope"], "分析边界": self.report["limits"], "告警": self.report["warnings"]}, ensure_ascii=False, indent=2))

    def save_settings(self):
        try:
            write_json(self.settings_path, {"default_root": self.path.get(), "codex": self.exe.get()})
        except OSError:
            pass

    def close(self):
        self.save_settings()
        self.cancel.set()
        if self.busy and self.worker and self.worker.is_alive():
            self.status.set("正在停止任务并关闭…")
            self.root.after(200, self.close)
        else:
            self.root.destroy()


def run():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
