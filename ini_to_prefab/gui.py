from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# Support both double-click/python gui.py and python -m ini_to_prefab.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


from ini_to_prefab.default_paths import bind_path, display_path, gui_path


class App(tk.Tk):
    def __init__(self, settings_file=None) -> None:
        super().__init__()
        self.title('INI 一键转 Prefab')
        self.geometry('940x620')
        from ini_to_prefab.settings import load_settings, settings_path
        self.settings_file = Path(settings_file) if settings_file else settings_path()
        saved, warning = load_settings(self.settings_file)
        self.ini = tk.StringVar(value=saved['ini'])
        self.output = tk.StringVar(value=saved['prefab_root'])
        self.atlas = tk.StringVar(value=saved['atlas_output_root'])
        self.dependency_report = tk.StringVar(value=saved['dependency_report'])
        self.include_ai_widgets = tk.BooleanVar(value=False)
        # 保留原层级目前是工具的固定策略，不允许 GUI 配置覆盖。
        self.preserve = tk.BooleanVar(value=True)
        self.generate_prefab_meta = tk.BooleanVar(value=False)
        self.generation_time = tk.StringVar(value='生成耗时：未生成')
        self.events = queue.Queue()
        self.running = False
        self.result_dir = None
        self.prefab_dir = None
        self.last_conversion: tuple[Path, Path] | None = None
        self._build()
        if warning: self.log.insert('end', warning + '\n')
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.after(100, self._poll)

    def _build(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.pack(fill='both', expand=True)
        fields = [('源 INI', self.ini, 'file'), ('Prefab 输出根目录', self.output, 'dir'),
                  ('图集输出目录', self.atlas, 'dir'),
                  ('动态模板检测结果（可选）', self.dependency_report, 'json')]
        for row, (label, var, kind) in enumerate(fields):
            ttk.Label(root, text=label, width=27).grid(row=row, column=0, sticky='w', pady=5)
            entry = ttk.Entry(root, textvariable=var)
            entry.grid(row=row, column=1, sticky='ew', pady=5)
            bind_path(entry, var)
            entry.bind('<FocusOut>', lambda event: self._save_settings(), add='+')
            ttk.Button(root, text='浏览', command=lambda v=var, k=kind: self._browse(v, k)).grid(row=row, column=2, padx=5)
        root.columnconfigure(1, weight=1)
        actions_row = len(fields)
        self.preserve_widget = ttk.Checkbutton(root, text='保留原层级（已固定启用）', variable=self.preserve,
                                               state='disabled')
        self.preserve_widget.grid(row=actions_row, column=0, sticky='w')
        ttk.Checkbutton(root, text='生成meta', variable=self.generate_prefab_meta).grid(
            row=actions_row, column=1, sticky='w')
        ttk.Checkbutton(root, text='包含已自行复核的 AI 模板建议', variable=self.include_ai_widgets).grid(
            row=actions_row + 1, column=0, columnspan=3, sticky='w')
        self.run_button = ttk.Button(root, text='一键转换', command=self._run)
        self.run_button.grid(row=actions_row, column=2, pady=10)
        self.progress = ttk.Progressbar(root, mode='indeterminate')
        self.progress.grid(row=actions_row + 2, column=0, columnspan=3, sticky='ew')
        self.log = tk.Text(root, height=23, wrap='word')
        self.log.grid(row=actions_row + 3, column=0, columnspan=3, sticky='nsew', pady=8)
        root.rowconfigure(actions_row + 3, weight=1)
        self.open_button = ttk.Button(root, text='打开报告目录', command=self._open, state='disabled')
        self.open_button.grid(row=actions_row + 4, column=2)
        self.prefab_button = ttk.Button(root, text='打开 Prefab 目录', command=self._open_prefab, state='disabled')
        self.prefab_button.grid(row=actions_row + 4, column=1, sticky='e')
        self.repair_button = ttk.Button(root, text='检查/修复资源引用', command=self._repair)
        self.repair_button.grid(row=actions_row + 5, column=0, sticky='w', pady=8)
        ttk.Label(root, text='Cocos 完成导入后，可检查当前 INI 对应的 Prefab。').grid(row=actions_row + 5, column=1, columnspan=2, sticky='w')
        ttk.Label(root, textvariable=self.generation_time).grid(row=actions_row + 6, column=0, columnspan=3, sticky='w')

    def _browse(self, var, kind):
        if kind == 'dir':
            value = filedialog.askdirectory()
        elif kind == 'json':
            value = filedialog.askopenfilename(filetypes=[('节点依赖检测结果', '*.json')])
        else:
            value = filedialog.askopenfilename(filetypes=[('INI', '*.ini')])
        if value:
            var.set(display_path(value))
            self._save_settings()

    def _run(self):
        if self.running:
            return
        if not self.ini.get().strip():
            messagebox.showerror('缺少源文件', '请选择需要转换的 INI 文件。')
            return
        ini = gui_path(self.ini.get().strip())
        self._save_settings()
        if not self.output.get().strip() or not self.atlas.get().strip():
            messagebox.showerror('缺少输出目录', '请填写 Prefab 输出根目录和图集输出目录。')
            return
        kwargs = dict(prefab_root=gui_path(self.output.get().strip()),
                      atlas_output_root=gui_path(self.atlas.get().strip()),
                      preserve_hierarchy=True,
                      generate_prefab_meta=self.generate_prefab_meta.get(),
                      progress=lambda message: self.events.put(('log', message)))
        if self.dependency_report.get().strip():
            kwargs.update(dependency_report=gui_path(self.dependency_report.get().strip()),
                          include_ai_widgets=self.include_ai_widgets.get())
        self.running = True
        started = time.perf_counter()
        self.generation_time.set('生成耗时：生成中…')
        self.result_dir = None
        self.open_button.configure(state='disabled')
        self.prefab_button.configure(state='disabled')
        self.run_button.configure(state='disabled')
        self.repair_button.configure(state='disabled')
        self.progress.start()
        self.log.delete('1.0', 'end')

        def worker():
            try:
                from ini_to_prefab.pipeline import automatic_convert
                result = automatic_convert(ini, **kwargs)
                self.events.put(('result', (result, time.perf_counter() - started)))
            except Exception as exc:
                self.events.put(('generation-error', (str(exc), time.perf_counter() - started)))
        threading.Thread(target=worker, daemon=True).start()

    def _repair(self):
        if self.running:
            return
        if not self.ini.get().strip() or not self.output.get().strip():
            messagebox.showerror('缺少路径', '请选择源 INI 并填写 Prefab 输出根目录。')
            return
        ini = gui_path(self.ini.get().strip())
        output = gui_path(self.output.get().strip())
        from ini_to_prefab.prefab_output import PrefabPaths, repair_paths
        from ini_to_prefab.toolkit import PROJECT_ROOT
        try:
            candidates = [path.resolve() for path in repair_paths(ini, output, PROJECT_ROOT)]
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('定位 Prefab 失败', str(exc))
            return
        prefab = candidates[0] if candidates else PrefabPaths.from_source(ini, output).flat
        if len(candidates) > 1:
            source, previous = self.last_conversion or (None, None)
            if source == ini.resolve() and previous in candidates:
                prefab = previous
            else:
                selected = filedialog.askopenfilename(parent=self, title='选择要检查的 Prefab',
                                                      initialdir=str(prefab.parent), initialfile=prefab.name,
                                                      filetypes=[('Prefab', '*.prefab')])
                if not selected:
                    return
                prefab = Path(selected).resolve()
                if prefab not in candidates:
                    messagebox.showerror('所选 Prefab 不匹配', '请选择当前 INI 对应的文件。\n' + '\n'.join(map(str, candidates)))
                    return
        self._save_settings()
        self.running = True
        self.run_button.configure(state='disabled')
        self.repair_button.configure(state='disabled')
        self.progress.start()
        self.log.insert('end', '\n检查/修复：' + str(prefab) + '\n')

        def worker():
            try:
                if not candidates:
                    raise FileNotFoundError(f'未找到属于当前 INI 的 Prefab：{prefab}')
                from ini_to_prefab.reference_repair import repair_references
                result = repair_references(prefab, progress=lambda message: self.events.put(('log', message)))
                self.events.put(('repair-result', result))
            except Exception as exc:
                self.events.put(('error', '资源引用检查：' + str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                duration_text = None
                if kind in ('result', 'generation-error'):
                    payload, elapsed = payload
                    duration_text = f'生成耗时：{elapsed:.2f} 秒'
                if kind == 'log':
                    self.log.insert('end', payload + '\n')
                else:
                    self.running = False
                    self.run_button.configure(state='normal')
                    self.repair_button.configure(state='normal')
                    self.progress.stop()
                    if kind == 'repair-result':
                        self.result_dir = payload.report_path.parent
                        self.prefab_dir = payload.prefab_path.parent
                        self.open_button.configure(state='normal')
                        self.prefab_button.configure(state='normal')
                        if payload.ok:
                            count = payload.report['changedReferences']
                            self.log.insert('end', f'检查完成：修复 {count} 处引用，当前缺失引用为 0。\n')
                            self.log.insert('end', '如 Cocos 已打开此 Prefab，请重新打开以刷新引用。\n')
                        else:
                            self.log.insert('end', '检查/修复失败：' + payload.report.get('error', '') + '\n')
                        if payload.report.get('cleanup') == 'failed':
                            self.log.insert('end', '临时清理失败：' + payload.report.get('cleanupError', '') + '\n')
                        self.log.insert('end', '报告：' + str(payload.report_path) + '\n')
                        self.log.see('end')
                        continue
                    if kind in ('error', 'generation-error'):
                        self.log.insert('end', '转换失败：' + payload + '\n')
                    else:
                        self.result_dir = payload.report_path.parent
                        self.prefab_dir = payload.prefab_path.parent
                        self.prefab_button.configure(state='normal' if payload.ok else 'disabled')
                        self.open_button.configure(state='normal')
                        if payload.ok:
                            if source := payload.report.get('input'):
                                self.last_conversion = (Path(source).resolve(), payload.prefab_path.resolve())
                            review = payload.report.get('reviewSummary', {})
                            self.log.insert('end', f"图集：{payload.report.get('atlasOutput', '')}\n报告：{payload.report_path}\n")
                            if payload.report.get('cleanup') == 'failed':
                                self.log.insert('end', '临时清理失败：' + payload.report.get('cleanupError', '') + '\n')
                            self.log.insert('end', f"\nPrefab：{payload.prefab_path}\n自动简化操作：{review.get('selected', 0)}；保留项：{review.get('retained', 0)}\n静态转换已完成，转换告警和运行时待确认项见报告。\n")
                            if payload.report.get('widgetManifest'):
                                info = payload.report['widgetManifest']
                                widgets = payload.report.get('widgets', [])
                                reused = [widget for widget in widgets if widget.get('action') == 'reused']
                                shared = sum(bool(widget.get('shared')) for widget in reused)
                                count = len(widgets) - len(reused)
                                summary = f'本次已发布 {count} 个动态 Widget。' if count else '本次未生成动态 Widget。'
                                if shared:
                                    summary += f' 已复用 {shared} 个公共控件。'
                                if len(reused) > shared:
                                    summary += f' 已沿用 {len(reused) - shared} 个原 Widget。'
                                self.log.insert('end', f"{summary}\n未解析入口：{len(info['pending'])} 个。"
                                                       f"未采用 AI 建议：{info['excludedAi']} 个。\n")
                        else:
                            self.log.insert('end', '转换失败：' + payload.report.get('error', '') + '\n现场：' + payload.report.get('workDirectory', '') + '\n')
                    if duration_text:
                        self.generation_time.set(duration_text)
                        status = '成功' if kind == 'result' and payload.ok else '失败'
                        self.log.insert('end', f'{duration_text}\n转换状态：{status}\n')
                self.log.see('end')
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _save_settings(self):
        from ini_to_prefab.settings import save_settings
        try:
            save_settings(self.settings_file, {'ini': self.ini.get(), 'prefab_root': self.output.get(),
                'atlas_output_root': self.atlas.get(),
                'dependency_report': self.dependency_report.get(),
                'preserve_hierarchy': True})
        except OSError as exc:
            if hasattr(self, 'log'): self.log.insert('end', '路径配置保存失败：' + str(exc) + '\n')

    def _close(self):
        self._save_settings()
        if self.running:
            messagebox.showwarning('正在转换', '请等待转换结束后关闭，以免中断资源发布。')
            return
        self.destroy()

    def _open_prefab(self):
        if self.prefab_dir:
            os.startfile(str(self.prefab_dir))

    def _open(self):
        if self.result_dir:
            os.startfile(str(self.result_dir))


def main():
    App().mainloop()


if __name__ == '__main__':
    main()
