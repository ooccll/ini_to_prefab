"""Desktop and command-line entry points for the UITex atlas converter."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread


def summary(result) -> str:
    return f'转换结束。成功 {result.succeeded} 个，跳过 {result.skipped} 个，失败 {result.failed} 个。'


def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from ini_to_prefab.atlas_batch import convert_directory

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title('UITex 批量转 Cocos 图集')
            self.geometry('760x500')
            self.minsize(580, 380)
            self.source = tk.StringVar()
            self.destination = tk.StringVar()
            self.status = tk.StringVar(value='选择源目录和输出目录，工具会递归查找 UITex。')
            self.events = Queue()
            self.running = False
            self.output = None
            self.inputs = []
            self.build()
            self.protocol('WM_DELETE_WINDOW', self.close)

        def build(self):
            main = ttk.Frame(self, padding=14)
            main.pack(fill='both', expand=True)
            main.columnconfigure(1, weight=1)
            main.rowconfigure(4, weight=1)

            fields = [
                ('UITex 源目录', self.source),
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

            self.run_button = ttk.Button(main, text='开始转换', command=self.start)
            self.run_button.grid(row=2, column=2, sticky='e', pady=10)
            self.open_button = ttk.Button(main, text='打开输出目录', command=self.open_output, state='disabled')
            self.open_button.grid(row=2, column=1, sticky='e', padx=(0, 8), pady=10)
            self.progress = ttk.Progressbar(main, mode='indeterminate')
            self.progress.grid(row=3, column=0, columnspan=3, sticky='ew')

            log_frame = ttk.Frame(main)
            log_frame.grid(row=4, column=0, columnspan=3, sticky='nsew', pady=10)
            self.log = tk.Text(log_frame, wrap='word', state='disabled')
            scrollbar = ttk.Scrollbar(log_frame, command=self.log.yview)
            self.log.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side='right', fill='y')
            self.log.pack(side='left', fill='both', expand=True)
            ttk.Label(main, textvariable=self.status).grid(row=5, column=0, columnspan=3, sticky='w')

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
                messagebox.showerror('缺少目录', '请选择 UITex 源目录和图集输出目录。', parent=self)
                return
            self.output = None
            self.open_button.configure(state='disabled')
            self.running = True
            for widget in self.inputs + [self.run_button]:
                widget.configure(state='disabled')
            self.status.set('正在转换…')
            self.write_log(f'源目录 {source}\n输出目录 {destination}', clear=True)
            self.progress.start()

            def worker():
                try:
                    result = convert_directory(Path(source), Path(destination),
                                               progress=lambda message: self.events.put(('log', message)))
                except Exception as exc:
                    self.events.put(('error', str(exc)))
                else:
                    self.events.put(('result', (result, Path(destination).expanduser().absolute())))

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
                    result, self.output = payload
                    message = summary(result)
                    self.write_log(message)
                    self.status.set(message)
                    if self.output.is_dir():
                        self.open_button.configure(state='normal')
                self.running = False
                self.progress.stop()
                for widget in self.inputs + [self.run_button]:
                    widget.configure(state='normal')
                return
            self.after(75, self.poll)

        def open_output(self):
            try:
                os.startfile(str(self.output))
            except OSError as exc:
                messagebox.showerror('无法打开输出目录', str(exc), parent=self)

        def close(self):
            if self.running:
                messagebox.showinfo('正在转换', '请等待本批次结束后关闭窗口。', parent=self)
                return
            self.destroy()

    App().mainloop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='递归转换 UITex 目录，生成 Cocos Creator 图集。')
    parser.add_argument('source', type=Path, nargs='?', metavar='源目录')
    parser.add_argument('destination', type=Path, nargs='?', metavar='输出目录')
    args = parser.parse_args(argv)
    if args.source is None and args.destination is None:
        run_gui()
        return 0
    if args.destination is None:
        parser.error('请同时指定源目录和输出目录。')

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
