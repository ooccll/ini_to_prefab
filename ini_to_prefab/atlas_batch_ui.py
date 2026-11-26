"""Desktop and command-line entry points for the standalone image converter."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread

from ini_to_prefab.default_paths import DEFAULT_ATLAS_ROOT


def summary(result) -> str:
    return f'图集和独立图片转换结束。成功 {result.succeeded} 项，跳过 {result.skipped} 项，失败 {result.failed} 项。'


def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from ini_to_prefab.atlas_batch import (convert_directory, slice_destination_for,
                                          texture_destination_for, resource_destination_for)

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title('Cocos 图集和独立图片批量转换')
            self.geometry('760x540')
            self.minsize(580, 380)
            self.source = tk.StringVar()
            self.destination = tk.StringVar(value=DEFAULT_ATLAS_ROOT.as_posix())
            self.slices = tk.StringVar()
            self.texture = tk.StringVar()
            self.resource = tk.StringVar()
            self.status = tk.StringVar(value='选择素材源目录，工具会递归查找 UITex 和独立图片。')
            self.events = Queue()
            self.running = False
            self.inputs = []
            self.build()
            self.destination.trace_add('write', self.update_output_destinations)
            self.update_output_destinations()
            self.protocol('WM_DELETE_WINDOW', self.close)

        def build(self):
            main = ttk.Frame(self, padding=14)
            main.pack(fill='both', expand=True)
            main.columnconfigure(1, weight=1)
            main.rowconfigure(7, weight=1)

            fields = [
                ('素材源目录', self.source),
                ('图集输出目录', self.destination),
            ]
            for row, (label, variable) in enumerate(fields):
                ttk.Label(main, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=4)
                entry = ttk.Entry(main, textvariable=variable)
                entry.grid(row=row, column=1, sticky='ew', pady=4)
                browse = ttk.Button(main, text='浏览…', command=lambda v=variable: self.browse(v))
                browse.grid(row=row, column=2, padx=(8, 0), pady=4)
                self.inputs.extend((entry, browse))
            self.inputs[0].focus_set()

            for row, (label, variable) in enumerate([('图集散图目录', self.slices),
                                                    ('独立图片输出目录', self.texture),
                                                    ('隔离资源输出目录', self.resource)], start=2):
                ttk.Label(main, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=4)
                ttk.Entry(main, textvariable=variable, state='readonly').grid(row=row, column=1, sticky='ew', pady=4)

            actions = ttk.Frame(main)
            actions.grid(row=5, column=0, columnspan=3, sticky='e', pady=10)
            self.output_buttons = []
            for label, variable in [('打开图集目录', self.destination), ('打开散图目录', self.slices),
                                    ('打开图片目录', self.texture), ('打开 Resource', self.resource)]:
                button = ttk.Button(actions, text=label, state='disabled', command=lambda v=variable: self.open_output(v.get()))
                button.pack(side='left', padx=(0, 8))
                self.output_buttons.append((button, variable))
            self.run_button = ttk.Button(actions, text='开始转换', command=self.start)
            self.run_button.pack(side='left')
            self.progress = ttk.Progressbar(main, mode='indeterminate')
            self.progress.grid(row=6, column=0, columnspan=3, sticky='ew')

            log_frame = ttk.Frame(main)
            log_frame.grid(row=7, column=0, columnspan=3, sticky='nsew', pady=10)
            self.log = tk.Text(log_frame, wrap='word', state='disabled')
            scrollbar = ttk.Scrollbar(log_frame, command=self.log.yview)
            self.log.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side='right', fill='y')
            self.log.pack(side='left', fill='both', expand=True)
            ttk.Label(main, textvariable=self.status).grid(row=8, column=0, columnspan=3, sticky='w')

        def update_output_destinations(self, *_):
            value = self.destination.get().strip()
            try:
                texture = texture_destination_for(Path(value)).as_posix() if value else ''
                slices = slice_destination_for(Path(value)).as_posix() if value else ''
                resource = resource_destination_for(Path(value)) if value else None
                resource = resource.as_posix() if resource is not None else '沿用图集和独立图片目录'
            except (OSError, RuntimeError, ValueError):
                texture = slices = resource = ''
            self.texture.set(texture)
            self.slices.set(slices)
            self.resource.set(resource)
            for button, _ in self.output_buttons:
                button.configure(state='disabled')

        def browse(self, variable):
            value = filedialog.askdirectory(parent=self, mustexist=variable is self.source)
            if value:
                variable.set(value)

        def write_log(self, message, *, clear=False):
            self.log.configure(state='normal')
            if clear:
                self.log.delete('1.0', 'end')
            self.log.insert('end', message + '\n')
            self.log.see('end')
            self.log.configure(state='disabled')

        def start(self):
            source, destination = self.source.get().strip(), self.destination.get().strip()
            if not source or not destination:
                messagebox.showerror('缺少目录', '请选择素材源目录和图集输出目录。', parent=self)
                return
            self.running = True
            self.update_output_destinations()
            for widget in self.inputs + [self.run_button]:
                widget.configure(state='disabled')
            self.status.set('正在转换…')
            self.write_log(f'源目录 {source}\n图集输出 {destination}\n图集散图 {self.slices.get()}\n'
                           f'独立图片输出 {self.texture.get()}\n隔离资源输出 {self.resource.get()}'
                           '\n隔离目录：icon、Active、Adventure、ChaptersTga、item_pic'
                           '\nicon/item_pic UITex：1 帧转单图，多帧转图集。', clear=True)
            self.progress.start()

            def worker():
                try:
                    result = convert_directory(Path(source), Path(destination),
                                               progress=lambda message: self.events.put(('log', message)))
                except Exception as exc:
                    self.events.put(('error', str(exc)))
                else:
                    self.events.put(('result', result))

            Thread(target=worker).start()
            self.after(75, self.poll)

        def poll(self):
            for _ in range(100):
                try:
                    kind, payload = self.events.get_nowait()
                except Empty:
                    break
                if kind == 'log':
                    self.write_log(payload)
                    continue
                if kind == 'error':
                    self.status.set('转换失败，详情见上方日志。')
                    self.write_log(payload)
                else:
                    message = summary(payload)
                    self.write_log(message)
                    self.status.set(message)
                    for button, variable in self.output_buttons:
                        path = variable.get().strip()
                        if path and Path(path).expanduser().is_dir():
                            button.configure(state='normal')
                self.running = False
                self.progress.stop()
                for widget in self.inputs + [self.run_button]:
                    widget.configure(state='normal')
                return
            self.after(75, self.poll)

        def open_output(self, path):
            try:
                os.startfile(str(Path(path.strip()).expanduser().absolute()))
            except (OSError, RuntimeError, ValueError) as exc:
                messagebox.showerror('无法打开输出目录', str(exc), parent=self)

        def close(self):
            if self.running:
                messagebox.showinfo('正在转换', '请等待本批次结束后关闭窗口。', parent=self)
                return
            self.destroy()

    App().mainloop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='递归转换 UITex 图集和独立图片，生成 Cocos Creator 资源。')
    parser.add_argument('source', type=Path, nargs='?', metavar='素材源目录')
    parser.add_argument('destination', type=Path, nargs='?', metavar='图集输出目录',
                        default=DEFAULT_ATLAS_ROOT, help=f'默认 {DEFAULT_ATLAS_ROOT.as_posix()}')
    args = parser.parse_args(argv)
    if args.source is None:
        run_gui()
        return 0
    from ini_to_prefab.atlas_batch import convert_directory
    try:
        result = convert_directory(args.source, args.destination)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'转换失败：{exc}', file=sys.stderr)
        return 1
    print(summary(result))
    return int(result.failed > 0)


if __name__ == '__main__':
    raise SystemExit(main())
