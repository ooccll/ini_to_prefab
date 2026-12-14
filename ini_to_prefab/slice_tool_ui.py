"""Desktop and command-line entry points for bulk nine-slice settings."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from queue import Empty, Queue
import sys
from tempfile import NamedTemporaryFile
from threading import Thread

from ini_to_prefab import all_slices as slice_tool
from ini_to_prefab.default_paths import DEFAULT_ATLAS_ROOT, DEFAULT_TEXTURE_ROOT, display_path, gui_path


GROUPS = {'changes': '待修改帧', 'matching': '无需修改帧', 'warnings': '告警'}
PAGE_SIZE = 200


def borders(values):
    return ' / '.join(str(value) for value in values)


def border_mode(values):
    left, right, top, bottom = values
    if left or right:
        return '九宫' if top or bottom else '横三宫'
    return '纵三宫' if top or bottom else '无边距'


def summary(result):
    text = (f"扫描 {result['atlasCount']} 个图集，{result['singleCount']} 张独立图，共读取 {result['frameCount']} 帧。"
            f"需修改 {len(result['changes'])} 帧，新建 {result['newMetaCount']} 份 META，无需修改 {result['unchanged']} 帧，"
            f"告警 {len(result['warnings'])} 条。")
    return text + (' 检测到上次中断的写入，请先恢复。' if result.get('recoveryPending') else '')


def row_details(row):
    lines = []
    for key, label in [('message', '告警'), ('image', '源图片'), ('target', '目标资源'),
                       ('frame', '帧号'), ('name', '帧名')]:
        if row.get(key) is not None:
            lines.append(f'{label}　{row[key]}')
    if 'before' in row:
        lines.append(f"目标模式　{border_mode(row['after'])}")
        values = borders(row['before'])
        if row['before'] != row['after']:
            values += ' → ' + borders(row['after'])
        lines.append(f"边距（左 / 右 / 上 / 下）　{values}")
    lines.extend(row.get('notes', []))
    return '\n'.join(lines)


def check_report_path(path):
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding='utf-8-sig'))
        except (ValueError, UnicodeError):
            previous = None
        if not isinstance(previous, dict) or previous.get('kind') != 'ini-cocos-slices':
            raise ValueError(f'报告路径已被其他文件占用，请另选文件名：{path}')


def save_report(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    check_report_path(path)
    stream = NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class SliceWindow:
    """Keep Tk calls on the main thread while scans and publication run in a worker."""

    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText

        self.root = root
        root.title('UI 九宫批量设置工具')
        root.geometry('1100x750')
        root.minsize(820, 620)
        main = ttk.Frame(root, padding=14)
        main.pack(fill='both', expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(5, weight=1)

        self.recursive = tk.BooleanVar(value=True)
        self.overwrite = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value='选择资源目录后扫描预览。')
        self.events = Queue()
        self.running = False
        self.plan = self.result = None
        self.applied = False
        self.inputs = []
        self.page = 0
        self.group = tk.StringVar(value='changes')
        self.page_text = tk.StringVar()
        ttk.Label(main, text='资源目录\n每行一个').grid(row=0, column=0, padx=(0, 12))
        self.directories = ScrolledText(main, height=3, width=48, wrap='none', undo=True)
        self.directories.grid(row=0, column=1, sticky='ew')
        self.directories.insert('1.0', '\n'.join(map(display_path, (DEFAULT_ATLAS_ROOT, DEFAULT_TEXTURE_ROOT))))
        self.directories.edit_modified(False)
        buttons = ttk.Frame(main)
        buttons.grid(row=0, column=2, padx=(8, 0))
        add = ttk.Button(buttons, text='添加目录…', command=self.browse)
        add.pack(fill='x')
        remove = ttk.Button(buttons, text='移除当前行', command=self.remove_directory)
        remove.pack(fill='x', pady=(4, 0))
        self.inputs.extend([self.directories, add, remove])
        options = ttk.Frame(main)
        options.grid(row=1, column=0, columnspan=3, sticky='w', pady=8)
        ttk.Label(options, text='九宫边距　宽、高各取 1/3（向下取整）').pack(side='left')
        for label, var in [('递归处理子目录', self.recursive), ('覆盖已有九宫配置', self.overwrite)]:
            check = ttk.Checkbutton(options, text=label, variable=var)
            check.pack(side='left', padx=12)
            self.inputs.append(check)
        actions = ttk.Frame(main)
        actions.grid(row=3, column=0, columnspan=3, sticky='ew', pady=(6, 8))
        self.scan_button = ttk.Button(actions, text='扫描预览', command=self.scan)
        self.apply_button = ttk.Button(actions, text='应用更改', command=self.apply)
        self.export_button = ttk.Button(actions, text='导出报告…', command=self.export)
        for button in (self.scan_button, self.apply_button, self.export_button):
            button.pack(side='left', padx=(0, 8))
        self.progress = ttk.Progressbar(actions, mode='indeterminate', length=105)
        self.progress.pack(side='right')
        self.log = ScrolledText(main, wrap='word', height=3, state='disabled')
        self.log.grid(row=9, column=0, columnspan=3, sticky='ew', pady=(6, 0))

        filters = ttk.Frame(main)
        filters.grid(row=4, column=0, columnspan=3, sticky='ew', pady=(0, 5))
        self.filters = {}
        for key, label in GROUPS.items():
            button = ttk.Radiobutton(filters, text=label, variable=self.group, value=key, command=self.switch_group)
            button.pack(side='left', padx=(0, 12))
            self.filters[key] = button
        self.next_button = ttk.Button(filters, text='下一页', width=7, command=lambda: self.turn_page(1))
        self.next_button.pack(side='right')
        ttk.Label(filters, textvariable=self.page_text, anchor='center', width=14).pack(side='right')
        self.prev_button = ttk.Button(filters, text='上一页', width=7, command=lambda: self.turn_page(-1))
        self.prev_button.pack(side='right')

        table = ttk.Frame(main)
        table.grid(row=5, column=0, columnspan=3, sticky='nsew')
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, show='headings', selectmode='browse')
        self.tree.grid(row=0, column=0, sticky='nsew')
        ybar = ttk.Scrollbar(table, command=self.tree.yview)
        xbar = ttk.Scrollbar(table, command=self.tree.xview, orient='horizontal')
        self.tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ybar.grid(row=0, column=1, sticky='ns')
        xbar.grid(row=1, column=0, sticky='ew')
        self.tree.bind('<<TreeviewSelect>>', self.select_row)
        ttk.Label(main, text='选中项详情').grid(row=6, column=0, columnspan=3, sticky='w', pady=(8, 3))
        self.detail = ScrolledText(main, wrap='word', height=7, state='disabled')
        self.detail.grid(row=7, column=0, columnspan=3, sticky='ew')
        ttk.Label(main, textvariable=self.status, wraplength=785).grid(row=8, column=0, columnspan=3, sticky='w', pady=(7, 0))
        self.directories.bind('<<Modified>>', self.directories_changed)
        for var in (self.recursive, self.overwrite):
            var.trace_add('write', self.invalidate)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.inputs[0].focus_set()
        self.render_page()
        self.controls()

    def directories_changed(self, _event):
        if self.directories.edit_modified():
            self.directories.edit_modified(False)
            self.invalidate()

    def browse(self):
        from tkinter import filedialog
        roots = self.paths()[0]
        initial = gui_path(roots[-1]).parent if roots else DEFAULT_ATLAS_ROOT.parent
        chosen = filedialog.askdirectory(parent=self.root, mustexist=True, initialdir=str(initial))
        if chosen:
            self.directories.insert('end-1c', ('\n' if roots else '') + display_path(chosen))
            self.directories.see('end')

    def remove_directory(self):
        text = self.directories
        start = text.index('insert linestart')
        if text.compare('insert lineend', '==', 'end-1c') and start != '1.0':
            start = text.index(start + ' -1c')
        text.delete(start, 'insert lineend +1c')
        text.focus_set()

    def paths(self):
        lines = self.directories.get('1.0', 'end-1c').splitlines()
        roots = tuple(v for line in lines if (v := line.strip().strip('"').strip()))
        return roots, self.recursive.get(), self.overwrite.get()

    def invalidate(self, *_):
        self.plan = self.result = None
        self.applied = False
        self.page = 0
        self.status.set('设置已更新，请扫描预览。')
        self.render_page()
        self.controls()

    def controls(self):
        for widget in self.inputs:
            widget.configure(state='disabled' if self.running else 'normal')
        self.scan_button.configure(state='disabled' if self.running or not self.paths()[0] else 'normal')
        pending = self.result and self.result.get('recoveryPending')
        can_apply = self.plan is not None and self.result and (pending or self.result['changes']) and not self.applied
        self.apply_button.configure(text='恢复上次写入' if pending else '应用更改',
                                    state='normal' if can_apply and not self.running else 'disabled')
        self.export_button.configure(state='normal' if self.result and not self.running else 'disabled')

    def switch_group(self):
        self.page = 0
        self.render_page()

    def turn_page(self, step):
        self.page += step
        self.render_page()

    def rows(self):
        return self.result[self.group.get()] if self.result else []

    def render_page(self):
        self.tree.delete(*self.tree.get_children())
        group = self.group.get()
        if group == 'warnings':
            columns = [('message', '告警原因', 440), ('image', '资源文件', 430)]
        else:
            columns = [('image', '图片', 192), ('frame', '帧号', 50), ('name', '帧名', 184), ('mode', '宫格模式', 72)]
            old_label = '原边距' if self.applied and group == 'changes' else '当前'
            columns.append(('before', f'{old_label}（左 / 右 / 上 / 下）', 145))
            if group == 'changes':
                new_label = '已写入' if self.applied else '预计'
                columns.append(('after', f'{new_label}（左 / 右 / 上 / 下）', 145))
        self.tree.configure(columns=[key for key, _, _ in columns])
        for key, label, width in columns:
            self.tree.heading(key, text=label, anchor='w')
            self.tree.column(key, width=width, minwidth=42, stretch=key in {'image', 'message', 'name'})
        rows = self.rows()
        pages = (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE
        self.page = max(0, min(self.page, pages - 1))
        self.page_text.set(f'{self.page + 1} / {pages}' if pages else '0 / 0')
        self.prev_button.configure(state='normal' if self.page > 0 else 'disabled')
        self.next_button.configure(state='normal' if self.page + 1 < pages else 'disabled')
        start = self.page * PAGE_SIZE
        for idx, row in enumerate(rows[start:start + PAGE_SIZE], start):
            fields = row
            if group != 'warnings':
                fields = dict(row, mode=border_mode(row['after']), before=borders(row['before']), after=borders(row['after']))
            values = [fields.get(key, '') for key, _, _ in columns]
            self.tree.insert('', 'end', iid=str(idx), values=values)
        self.set_details('')
        if rows:
            self.tree.selection_set(str(start))
            self.tree.yview_moveto(0)
        for key, title in GROUPS.items():
            if self.applied and key == 'changes':
                title = '已应用帧'
            if self.result:
                title += f'（{len(self.result[key])}）'
            self.filters[key].configure(text=title)

    def set_details(self, value):
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', value)
        self.detail.configure(state='disabled')

    def select_row(self, _event):
        selection = self.tree.selection()
        if selection:
            self.set_details(row_details(self.rows()[int(selection[0])]))

    def scan(self, recover_plan=None):
        if self.running:
            return
        cocos, recursive, overwrite = self.paths()
        if not cocos:
            return
        self.invalidate()

        def preview(log):
            if recover_plan is not None:
                slice_tool.recover(recover_plan)
            plan = slice_tool.scan([gui_path(p) for p in cocos], recursive=recursive, overwrite=overwrite, log=log)
            return plan, slice_tool.report(plan)

        self.start('recover' if recover_plan is not None else 'scan', preview)

    def apply(self):
        if self.running or self.applied or self.plan is None:
            return
        plan = self.plan
        if self.result.get('recoveryPending'):
            self.scan(recover_plan=plan)
            return
        if not self.result['changes']:
            return

        def publish(log):
            count = slice_tool.apply(plan, log=log)
            return count, slice_tool.report(plan)

        self.start('apply', publish)

    def start(self, operation, work):
        self.running = True
        self.controls()
        self.progress.start()
        self.status.set({'scan': '正在扫描图片资源…', 'apply': '正在应用宫格边距…',
                         'recover': '正在恢复上次写入并重新扫描…'}[operation])
        paths = self.paths()

        def worker():
            try:
                value = work(lambda text: self.events.put(('log', text)))
            except Exception as error:
                self.events.put(('error', str(error)))
            else:
                self.events.put((operation, value))

        Thread(target=worker).start()
        self.root.after(60, lambda: self.poll(paths))

    def append_log(self, message):
        self.log.configure(state='normal')
        self.log.insert('end', message + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def poll(self, paths):
        from tkinter import messagebox
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'log':
                self.append_log(str(value))
                self.status.set(str(value))
                continue
            self.running = False
            self.progress.stop()
            if self.paths() != paths:
                self.invalidate()
            elif kind == 'error':
                self.plan = None
                self.status.set('操作失败，请重新扫描。')
                messagebox.showerror('操作失败', value, parent=self.root)
            else:
                value, self.result = value
                if kind in ('scan', 'recover'):
                    self.plan = value
                    self.group.set(next((key for key in GROUPS if self.result[key]), 'changes'))
                    self.status.set(('上次写入已恢复。' if kind == 'recover' else '') + summary(self.result))
                else:
                    self.applied = True
                    self.status.set(f"已应用 {value} 帧，无需修改 {self.result['unchanged']} 帧，"
                                    f"告警 {len(self.result['warnings'])} 条。")
                self.render_page()
            self.append_log(value if kind == 'error' else self.status.get())
            self.controls()
            return
        self.root.after(60, lambda: self.poll(paths))

    def export(self):
        from tkinter import filedialog, messagebox
        path = filedialog.asksaveasfilename(parent=self.root, title='导出宫格扫描报告', defaultextension='.json',
                                            initialfile='宫格扫描报告.json', filetypes=[('JSON 报告', '*.json')])
        if path and self.result:
            try:
                save_report(Path(path), self.result)
            except (OSError, ValueError) as exc:
                messagebox.showerror('导出失败', str(exc), parent=self.root)

    def close(self):
        from tkinter import messagebox
        if self.running:
            messagebox.showinfo('正在处理', '请等待当前操作完成后关闭。', parent=self.root)
        else:
            self.root.destroy()


def run_gui():
    import tkinter as tk
    root = tk.Tk()
    SliceWindow(root)
    root.mainloop()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        run_gui()
        return 0
    parser = argparse.ArgumentParser(description='以帧宽高的 1/3 批量设置九宫边距。')
    parser.add_argument('--cocos-dir', required=True, action='append', type=Path, help='资源目录，可重复传入')
    parser.add_argument('--no-recursive', action='store_true', help='仅扫描当前目录')
    parser.add_argument('--keep-existing', action='store_true', help='保留已有非零边距的帧')
    parser.add_argument('--apply', action='store_true', help='将预览中的更改写入资源，默认仅预览')
    parser.add_argument('--report', type=Path, help='将含边距与告警的 JSON 报告保存到指定路径')
    args = parser.parse_args(argv)
    try:
        if args.report:
            check_report_path(args.report)
        plan = slice_tool.scan(args.cocos_dir, recursive=not args.no_recursive, overwrite=not args.keep_existing)
        result = slice_tool.report(plan)
        if args.apply and result.get('recoveryPending'):
            slice_tool.recover(plan)
            print('已恢复上次写入，重新扫描资源。')
            plan = slice_tool.scan(args.cocos_dir, recursive=not args.no_recursive, overwrite=not args.keep_existing)
            result = slice_tool.report(plan)
        print(summary(result))
        for row in result['warnings']:
            print(row_details(row))
        if args.apply:
            count = slice_tool.apply(plan)
            print(f'已应用 {count} 帧。')
            result = slice_tool.report(plan)
        if args.report:
            save_report(args.report, result)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'操作失败：{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
