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
from .report import export_tasks, load_report, merge_ai, save_report, sources_for, write_json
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
        self.button(second, "AI 分析选中项", self.analyze, side="left", padx=3)
        self.button(second, "导出 AI 任务包", self.export_tasks, side="left", padx=3)
        self.button(second, "导入 AI 结果", self.import_ai, side="left", padx=3)
        ttk.Label(ai, text="选中表格中的未解析项后分析，每批最多 5 条。AI 建议单独保留，带来源证据，可重试或换模型。").pack(anchor="w", pady=(7, 0))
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
        for name, title, width in zip(columns, ("状态", "加载方式", "宿主／挂载节点", "模板 INI／分节", "证据位置"), (100, 185, 330, 340, 220)):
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
            save_report(report, output, reuse_ai=True)
            return report, sources, output
        self.launch(operation, self.scanned)

    def scanned(self, result, message="已保存"):
        if result is None:
            return
        self.report, self.sources, self.output = result
        selected = self.report.get('selected_ini') or self.report.get('selected_directory')
        self.path.set(str(Path(self.report['ui_root']).parent / selected) if selected else self.report["default_root"])
        self.populate()
        self.set_detail("")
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
        self.table.delete(*self.table.get_children())
        for record in self.filtered():
            relations = record["relations"]
            def column(keys):
                return " | ".join(dict.fromkeys(" / ".join(r[k] for k in keys if r.get(k)).replace("ui/Config/Default/", "") for r in relations))
            state = "已解析" if record["status"] == "resolved" else "未解析"
            if record.get("ai_reviews"):
                state = "AI 待复核"
            host = column(("host_ini", "host_node")) or record["receiver_expression"] + "（未定位）"
            self.table.insert("", "end", iid=record["id"], values=(state, record["method"], host, column(("target_ini", "target_node")), f"{Path(record['file']).name}:{record['line']}"))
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
        text = f"已选中 {len(selected)} 条\n{record['file']}:{record['line']}\n静态状态：{record['status']}\n\n"
        self.set_detail(text + json.dumps(record, ensure_ascii=False, indent=2))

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

    def analyze(self):
        ids = self.chosen()
        if not ids:
            messagebox.showinfo("选择未解析项", "请先选中需要 AI 分析的未解析项（支持多选和 Ctrl+A）。")
            return
        executable = self.exe.get()
        model = self.selected_model()
        model_id = model["id"] if model else ""
        effort = "" if self.effort.get() == "默认" else self.effort.get()
        output, report = self.output, self.report
        def operation(progress):
            sources = sources_for(report)
            for index in range(0, len(ids), 5):
                if self.cancel.is_set():
                    raise InterruptedError("AI 分析已取消，已完成的批次保留在结果中")
                batch = ids[index:index + 5]
                progress(f"AI 批次 {index // 5 + 1}/{(len(ids) + 4) // 5}")
                response = analyze_batch(executable, model_id, effort, report, sources, batch, home_dir(), progress, self.cancel.is_set)
                write_json(output / f"ai-response-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{index // 5 + 1}.json", response)
                merge_ai(report, sources, response, response.get("provider_metadata", {}).get("model") or model_id or "Codex CLI 默认模型", set(batch))
                save_report(report, output)
            return len(ids)
        self.launch(operation, lambda count: (self.populate(), self.status.set(f"AI 已处理 {count} 条，建议待复核；已保存到 {output}")))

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
            sources = sources_for(report)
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
            sources = sources_for(report)
            count = merge_ai(report, sources, json.loads(Path(path).read_text(encoding="utf-8-sig")))
            save_report(report, self.output)
            return count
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
