"""Desktop and command-line entry points for scanning INI sprite slice settings."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from queue import Empty, Queue
import sys
from tempfile import NamedTemporaryFile
from threading import Thread

from ini_to_prefab import slice_tool
from ini_to_prefab.default_paths import DEFAULT_ATLAS_ROOT, bind_path, display_path, gui_path


MODES = {'10': '九宫', '11': '横三宫', '12': '纵三宫', '17': '九宫毛玻璃', '18': '横三宫毛玻璃', '19': '纵三宫毛玻璃'}
GROUPS = {'changes': '待修改帧', 'matching': '已符合帧', 'warnings': '告警'}
PAGE_SIZE = 200


def borders(values):
    return ' / '.join(str(value) for value in values)


def border_mode(values):
    left, right, top, bottom = values
    if left or right:
        return '九宫' if top or bottom else '横三宫'
    return '纵三宫' if top or bottom else '无边距'


def summary(result):
    text = (f"扫描 {result['iniCount']} 个 INI，找到 {result['referenceCount']} 处宫格引用。"
            f"需修改 {len(result['changes'])} 帧，已符合 {result['unchanged']} 帧，"
            f"告警 {len(result['warnings'])} 条。")
    return text + (' 检测到上次中断的写入，请先恢复。' if result.get('recoveryPending') else '')


def source_text(source):
    location = str(source.get('ini', ''))
    section = source.get('section')
    if section:
        location += f' [{section}]'
    mode = source.get('imageType')
    if mode is not None:
        location += f"  {MODES.get(str(mode), str(mode))}"
    return location.strip()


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
    sources = row.get('sources') or ([row] if row.get('ini') else [])
    lines.extend('来源　' + source_text(source) for source in sources)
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
        root.title('Cocos 图片三宫与九宫设置')
        root.geometry('1050x680')
        root.minsize(760, 510)
        main = ttk.Frame(root, padding=14)
        main.pack(fill='both', expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(5, weight=1)

        self.ini_dir = tk.StringVar()
        self.cocos_dir = tk.StringVar(value=display_path(DEFAULT_ATLAS_ROOT.parent))
        self.client_root = tk.StringVar()
        self.status = tk.StringVar(value='选择 INI 和 Cocos 资源目录后扫描。')
        self.events = Queue()
        self.running = False
        self.plan = self.result = None
        self.applied = False
        self.inputs = []
        self.page = 0
        self.group = tk.StringVar(value='changes')
        self.page_text = tk.StringVar()
        for index, (label, var) in enumerate([
            ('INI 目录', self.ini_dir), ('Cocos 资源目录', self.cocos_dir), ('旧客户端根目录（可选）', self.client_root)
        ]):
            ttk.Label(main, text=label).grid(row=index, column=0, sticky='w', padx=(0, 12), pady=3)
            entry = ttk.Entry(main, textvariable=var)
            bind_path(entry, var)
            entry.grid(row=index, column=1, sticky='ew', pady=3)
            select = ttk.Button(main, text='浏览…', command=lambda v=var: self.browse(v))
            select.grid(row=index, column=2, padx=(8, 0), pady=3)
            self.inputs.extend([entry, select])
        actions = ttk.Frame(main)
        actions.grid(row=3, column=0, columnspan=3, sticky='ew', pady=(6, 8))
        self.scan_button = ttk.Button(actions, text='扫描预览', command=self.scan)
        self.apply_button = ttk.Button(actions, text='应用更改', command=self.apply)
        self.export_button = ttk.Button(actions, text='导出报告…', command=self.export)
        for button in (self.scan_button, self.apply_button, self.export_button):
            button.pack(side='left', padx=(0, 8))
        self.progress = ttk.Progressbar(actions, mode='indeterminate', length=105)
        self.progress.pack(side='right')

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
        ttk.Label(main, text='选中项详情与引用来源').grid(row=6, column=0, columnspan=3, sticky='w', pady=(8, 3))
        self.detail = ScrolledText(main, wrap='word', height=7, state='disabled')
        self.detail.grid(row=7, column=0, columnspan=3, sticky='ew')
        ttk.Label(main, textvariable=self.status).grid(row=8, column=0, columnspan=3, sticky='w', pady=(7, 0))
        for var in (self.ini_dir, self.cocos_dir, self.client_root):
            var.trace_add('write', self.invalidate)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.inputs[0].focus_set()
        self.render_page()
        self.controls()

    def browse(self, variable):
        from tkinter import filedialog
        chosen = filedialog.askdirectory(parent=self.root, mustexist=True, initialdir=str(gui_path(variable.get())))
        if chosen:
            variable.set(display_path(chosen))

    def paths(self):
        return tuple(var.get().strip() for var in (self.ini_dir, self.cocos_dir, self.client_root))

    def invalidate(self, *_):
        self.plan = self.result = None
        self.applied = False
        self.page = 0
        self.status.set('目录已更新，请扫描预览。')
        self.render_page()
        self.controls()

    def controls(self):
        for widget in self.inputs:
            widget.configure(state='disabled' if self.running else 'normal')
        self.scan_button.configure(state='disabled' if self.running or not all(self.paths()[:2]) else 'normal')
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
            columns = [('message', '告警原因', 440), ('image', '图片', 200), ('ini', '来源 INI', 250)]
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
        ini, cocos, client = self.paths()
        if not ini or not cocos:
            return
        self.invalidate()

        def preview(log):
            if recover_plan is not None:
                slice_tool.recover(recover_plan)
            plan = slice_tool.scan(gui_path(ini), gui_path(cocos), client_root=gui_path(client) if client else None, log=log)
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
        self.status.set({'scan': '正在扫描 INI 和 Cocos 资源…', 'apply': '正在应用宫格边距…',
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

    def poll(self, paths):
        from tkinter import messagebox
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'log':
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
                    self.status.set(f"已应用 {value} 帧，原已符合 {self.result['unchanged']} 帧，"
                                    f"告警 {len(self.result['warnings'])} 条。")
                self.render_page()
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
    parser = argparse.ArgumentParser(description='根据 INI 引用预览和设置 Cocos 图片三宫、九宫边距。')
    parser.add_argument('--ini-dir', required=True, type=Path, help='递归扫描的 INI 目录')
    parser.add_argument('--cocos-dir', required=True, type=Path, help='已有 Cocos 资源所在目录')
    parser.add_argument('--client-root', type=Path, help='旧客户端根目录，用于解析图标 ID')
    parser.add_argument('--apply', action='store_true', help='将预览中的更改写入资源，默认仅预览')
    parser.add_argument('--report', type=Path, help='将含来源与告警的 JSON 报告保存到指定路径')
    args = parser.parse_args(argv)
    try:
        if args.report:
            check_report_path(args.report)
        plan = slice_tool.scan(args.ini_dir, args.cocos_dir, client_root=args.client_root)
        result = slice_tool.report(plan)
        if args.apply and result.get('recoveryPending'):
            slice_tool.recover(plan)
            print('已恢复上次写入，重新扫描资源。')
            plan = slice_tool.scan(args.ini_dir, args.cocos_dir, client_root=args.client_root)
            result = slice_tool.report(plan)
        print(summary(result))
        for key, title in GROUPS.items():
            if result[key]:
                print(title)
                for row in result[key]:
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
