"""Desktop batch refresh, independent of the single-file GUI and its preferences."""
from __future__ import annotations

import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .default_paths import TOOL_ROOT, bind_path, display_path, gui_path
from .prefab_batch import run_batch, scan_existing
from .prefab_output import default_directory
from .settings import load_settings, save_settings, settings_path
from .toolkit import read_json


def initial_paths(settings_file):
    if settings_file.is_file():
        return load_settings(settings_file)
    saved, warning = load_settings(settings_path())
    source = default_directory(gui_path(saved['ini'])) if saved['ini'] else None
    saved['ini'] = display_path(source or 'G:/HD/sword3-products/client/ui/Config/Default')
    return saved, warning


class App(tk.Tk):
    def __init__(self, settings_file=None):
        super().__init__()
        self.title('Prefab 批量重新转换')
        self.geometry('1060x760')
        self.minsize(820, 600)
        self.settings_file = Path(settings_file) if settings_file else TOOL_ROOT / 'state/batch-settings.json'
        saved, warning = initial_paths(self.settings_file)
        self.paths = {key: tk.StringVar(value=saved[key]) for key in
                      ('ini', 'prefab_root', 'atlas_output_root', 'dependency_report')}
        self.meta = tk.BooleanVar(value=False)
        self.ai = tk.BooleanVar(value=False)
        self.preserve = tk.BooleanVar(value=True)
        self.summary = tk.StringVar()
        self.status = tk.StringVar(value='先扫描匹配，再勾选需要重新转换的主界面。')
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.running = None
        self.scan = self.report = None
        self.eligible, self.checked, self.failed = set(), set(), set()
        self.inputs = []
        self._build()
        for key in ('ini', 'prefab_root'):
            self.paths[key].trace_add('write', self._invalidate)
        self._controls()
        if warning:
            self._log(warning)
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.after(80, self._poll)

    def _build(self):
        main = ttk.Frame(self, padding=12)
        main.pack(fill='both', expand=True)
        main.columnconfigure(1, weight=1)
        for i, (key, label) in enumerate(zip(self.paths, (
                '源 INI 根目录', 'Prefab 输出根目录', '图集输出目录', '动态模板检测结果（可选）'))):
            ttk.Label(main, text=label).grid(row=i, column=0, sticky='w', padx=(0, 12), pady=5)
            var = self.paths[key]
            entry = ttk.Entry(main, textvariable=var)
            entry.grid(row=i, column=1, sticky='ew')
            bind_path(entry, var)
            browse = ttk.Button(main, text='浏览', command=lambda k=key: self._browse(k))
            browse.grid(row=i, column=2, padx=(8, 0))
            self.inputs.extend((entry, browse))
        options = ttk.Frame(main)
        options.grid(row=4, columnspan=3, sticky='ew', pady=5)
        ttk.Checkbutton(options, text='保留原层级（固定启用）', variable=self.preserve,
                        state='disabled').pack(side='left')
        for text, var in [('生成meta', self.meta), ('包含已自行复核的 AI 模板建议', self.ai)]:
            box = ttk.Checkbutton(options, text=text, variable=var)
            box.pack(side='left', padx=12)
            self.inputs.append(box)
        actions = ttk.Frame(main)
        actions.grid(row=5, columnspan=3, sticky='ew', pady=5)
        self.scan_button = ttk.Button(actions, text='扫描匹配', command=self._scan)
        self.all_button = ttk.Button(actions, text='全选', command=lambda: self._select(True))
        self.none_button = ttk.Button(actions, text='全不选', command=lambda: self._select(False))
        self.start_button = ttk.Button(actions, text='开始批量转换', command=self._run)
        self.retry_button = ttk.Button(actions, text='仅重试失败项', command=lambda: self._run(retry=True))
        self.stop_button = ttk.Button(actions, text='停止转换', command=self._stop)
        for button in (self.scan_button, self.all_button, self.none_button, self.start_button,
                       self.retry_button, self.stop_button):
            button.pack(side='left', padx=(0, 6))
        self.open_button = ttk.Button(actions, text='打开报告目录', command=self._open)
        self.open_button.pack(side='right')
        ttk.Label(main, textvariable=self.summary).grid(row=6, columnspan=3, sticky='w', pady=(4, 6))

        panel = ttk.Frame(main)
        panel.grid(row=7, columnspan=3, sticky='nsew')
        main.rowconfigure(7, weight=3)
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(panel, columns=('check', 'prefab', 'ini', 'state'),
                                  show='headings', height=10, selectmode='browse')
        for key, label, width in [('check', '选择', 54), ('prefab', '已有 Prefab', 350),
                                  ('ini', '对应源 INI', 285), ('state', '状态 / 原因', 240)]:
            self.table.heading(key, text=label, anchor='center' if key == 'check' else 'w')
            self.table.column(key, width=width, minwidth=width if key == 'check' else 140,
                              stretch=key != 'check', anchor='center' if key == 'check' else 'w')
        self.table.tag_configure('skipped', foreground='#6b7280')
        self.table.tag_configure('success', foreground='#14703e')
        self.table.tag_configure('failed', foreground='#b32c22')
        self.table.grid(row=0, column=0, sticky='nsew')
        y = ttk.Scrollbar(panel, command=self.table.yview)
        x = ttk.Scrollbar(panel, orient='horizontal', command=self.table.xview)
        self.table.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        y.grid(row=0, column=1, sticky='ns')
        x.grid(row=1, column=0, sticky='ew')
        self.table.bind('<Button-1>', self._click)
        self.table.bind('<space>', lambda _: self._toggle(self.table.focus()))
        ttk.Label(main, text='点击选择列或按空格切换。转换会覆盖勾选的主预制，并按单文件规则处理其模板和资源。'
                  ).grid(row=8, columnspan=3, sticky='w', pady=5)
        self.progress = ttk.Progressbar(main)
        self.progress.grid(row=9, columnspan=3, sticky='ew')
        ttk.Label(main, textvariable=self.status, width=1).grid(row=10, columnspan=3, sticky='ew', pady=5)
        messages = ttk.Frame(main)
        messages.grid(row=11, columnspan=3, sticky='nsew')
        self.log = tk.Text(messages, height=6, width=1, wrap='word', state='disabled')
        scrollbar = ttk.Scrollbar(messages, command=self.log.yview)
        scrollbar.pack(side='right', fill='y')
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(fill='both', expand=True)
        main.rowconfigure(11, weight=1)

    def _browse(self, key):
        if key == 'dependency_report':
            value = filedialog.askopenfilename(filetypes=[('动态模板检测结果', '*.json')])
        else:
            value = filedialog.askdirectory()
        if value:
            self.paths[key].set(display_path(value))

    def _log(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def _save(self):
        try:
            save_settings(self.settings_file, {k: v.get().strip() for k, v in self.paths.items()})
        except OSError as exc:
            self._log(f'路径保存失败：{exc}')

    def _controls(self):
        idle = not self.running
        for widget in [*self.inputs, self.scan_button]:
            widget.configure(state='normal' if idle else 'disabled')
        for widget, enabled in [(self.all_button, idle and self.eligible), (self.none_button, idle and self.checked),
                                (self.start_button, idle and self.checked), (self.retry_button, idle and self.failed),
                                (self.stop_button, self.running == 'run' and not self.stop.is_set()),
                                (self.open_button, self.report)]:
            widget.configure(state='normal' if enabled else 'disabled')
        if self.scan:
            total = len(self.scan.items)
            self.summary.set(f'扫描 {total} 个    匹配 {len(self.eligible)} 个    跳过 {total - len(self.eligible)} 个'
                             f'    已勾选 {len(self.checked)} 个')
        else:
            self.summary.set('扫描只核对路径与发布记录，不写入 Prefab。')

    def _invalidate(self, *_):
        self.scan = None
        self.eligible.clear()
        self.checked.clear()
        self.failed.clear()
        self.table.delete(*self.table.get_children())
        self.progress['value'] = 0
        self.status.set('请扫描当前目录。')
        self._controls()

    def _click(self, event):
        if self.table.identify_column(event.x) == '#1':
            self._toggle(self.table.identify_row(event.y))

    def _toggle(self, iid):
        if not self.running and iid and int(iid) in self.eligible:
            self.checked.symmetric_difference_update({int(iid)})
            self.table.set(iid, 'check', '☑' if int(iid) in self.checked else '☐')
            self._controls()

    def _select(self, all_items):
        self.checked = self.eligible.copy() if all_items else set()
        for i in self.eligible:
            self.table.set(str(i), 'check', '☑' if all_items else '☐')
        self._controls()

    def _launch(self, kind, func, *args, **kwargs):
        self.running = kind
        self._controls()
        events = self.events

        def worker():
            try:
                events.put((kind, func(*args, **kwargs)))
            except Exception as exc:
                events.put(('error', str(exc) or type(exc).__name__))

        threading.Thread(target=worker, daemon=True).start()

    def _scan(self):
        source, root = (self.paths[key].get().strip() for key in ('ini', 'prefab_root'))
        if not source or not root:
            messagebox.showerror('缺少目录', '请选择源 INI 根目录和 Prefab 输出根目录。')
            return
        self._invalidate()
        self.status.set('正在扫描已有 Prefab…')
        self._launch('scan', scan_existing, gui_path(source), gui_path(root))

    def _show_scan(self, scan):
        self.scan = scan
        for i, item in enumerate(scan.items):
            if item.ini:
                self.eligible.add(i)
            self.table.insert('', 'end', iid=str(i), values=(
                '☑' if item.ini else '', item.prefab.relative_to(scan.prefab_root).as_posix(),
                item.ini.relative_to(scan.ini_root).as_posix() if item.ini else '—',
                '待转换 · ' + item.reason if item.ini else item.reason), tags=() if item.ini else ('skipped',))
        self.checked = self.eligible.copy()
        self.status.set('扫描完成，请核对勾选项。' if self.checked else '没有匹配到可重新转换的主预制。')
        self._log(f'扫描 {scan.prefab_root}，匹配 {len(self.checked)} / {len(scan.items)} 个。')

    def _run(self, retry=False):
        chosen = self.failed.copy() if retry else self.checked.copy()
        if self.running or not self.scan or not chosen:
            return
        atlas, manifest = (self.paths[key].get().strip() for key in ('atlas_output_root', 'dependency_report'))
        if not atlas:
            messagebox.showerror('缺少目录', '请选择图集输出目录。')
            return
        self._save()
        self.stop.clear()
        self.report = None
        self.progress.configure(maximum=len(chosen), value=0)
        self.status.set('正在检查批量转换参数…')
        self._log(f'本次准备转换 {len(chosen)} 个界面。')
        self.requested = len(chosen)
        events = self.events
        self._launch('run', run_batch, self.scan, {self.scan.items[i].prefab for i in chosen},
                     atlas_output_root=gui_path(atlas), dependency_report=gui_path(manifest) if manifest else None,
                     generate_prefab_meta=self.meta.get(), include_ai_widgets=self.ai.get(), stop=self.stop,
                     notify=lambda kind, data: events.put((kind, data)))

    def _stop(self):
        self.stop.set()
        self.status.set('已请求停止，当前界面处理完后将停止。')
        self._controls()

    def _row(self, i, text, tag=''):
        self.table.set(str(i), 'state', text)
        self.table.item(str(i), tags=(tag,) if tag else ())

    def _event(self, kind, data):
        if kind == 'log':
            self._log(data)
        elif kind == 'report':
            self.report = data
            self._controls()
        elif kind == 'start':
            self._row(data, '转换中…')
            self.table.see(str(data))
            name = self.scan.items[data].ini.name
            if not self.stop.is_set():
                self.status.set(f"{int(self.progress['value']) + 1} / {self.requested}    正在转换 {name}")
            self._log('开始转换：' + name)
        elif kind == 'finish':
            i, row = data
            self.failed.discard(i)
            if row['status'] == 'failed':
                self.failed.add(i)
            label = {'success': '成功', 'failed': '失败', 'skipped': '跳过'}[row['status']]
            detail = f"{row['seconds']:.2f} 秒" if row['status'] == 'success' else row['reason']
            if row.get('retainedWidgets'):
                detail += f" · 沿用 {len(row['retainedWidgets'])} 个原 Widget"
            if row['status'] == 'success' and row.get('warnings'):
                detail += f" · {row['warnings']} 条告警"
            self._row(i, f'{label} · {detail}', row['status'])
            self._log(f"{label}  {self.scan.items[i].ini.name}  {detail}")
            self.progress['value'] = self.progress['value'] + 1
        else:
            self.running = None
            if kind == 'scan':
                self._show_scan(data)
            elif kind == 'error':
                self.status.set('操作失败，详见日志。')
                self._log('操作失败：' + data)
            elif kind == 'run':
                try:
                    result = read_json(data)
                except (OSError, ValueError) as exc:
                    self.status.set('任务结束，无法读取批量报告。')
                    self._log(f'无法读取报告 {data}：{exc}')
                    self._controls()
                    return
                for i, row in enumerate(result['items']):
                    if row['status'] == 'stopped':
                        self._row(i, '已停止，未执行')
                counts = result['counts']
                label = '已停止' if result['status'] == 'stopped' else '批量转换结束'
                self.status.set(f"{label}    成功 {counts.get('success', 0)}    失败 {counts.get('failed', 0)}"
                                f"    跳过 {counts.get('skipped', 0)}    未选 {counts.get('unselected', 0)}"
                                f"    未执行 {counts.get('stopped', 0)}    耗时 {result['seconds']:.2f} 秒")
                self._log(self.status.get() + '\n报告：' + str(data))
            self._controls()

    def _poll(self):
        try:
            while True:
                self._event(*self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _open(self):
        if self.report:
            os.startfile(str(self.report.parent))

    def _close(self):
        if self.running:
            messagebox.showwarning('任务进行中', '请等待任务结束后关闭。批量转换时可点击“停止转换”。')
            return
        self._save()
        self.destroy()


if __name__ == '__main__':
    App().mainloop()
