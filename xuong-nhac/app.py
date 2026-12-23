"""Xưởng Nhạc - giao diện (CustomTkinter)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from tkinter import TclError, filedialog, messagebox

import customtkinter as ctk

import core

BG, CARD, FIELD, LINE = "#170c14", "#23121e", "#12090f", "#5c2748"
PINK, PINK_DARK, SOFT, TEXT, MUTED = "#ec4899", "#db2777", "#f9a8d4", "#fdf2f8", "#d8a4c0"
OK, WARN, ERR, GREY = "#4ade80", "#facc15", "#fb7185", "#442138"
FORMAT_LABELS = {"MP3 320k": "mp3", "WAV 16-bit": "wav", "M4A (AAC)": "m4a"}


def fmt_time(sec):
    return f"{int(sec) // 60}:{int(sec) % 60:02d}" if sec else "--:--"


def open_folder(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        self.title(core.APP_NAME)
        self.geometry("900x780")
        self.minsize(820, 680)

        self.history = core.History()
        self.settings = core.JsonStore(core.data_dir() / "settings.json", {
            "output_dir": str(core.default_output_dir()), "watch_dir": str(core.downloads_dir()),
            "format": "MP3 320k", "embed_cover": True, "save_cover": False, "artist": "", "album": ""})
        s = self.settings.data
        self.format = ctk.StringVar(value=s["format"] if s["format"] in FORMAT_LABELS else "MP3 320k")
        self.embed = ctk.BooleanVar(value=bool(s["embed_cover"]))
        self.save_cover = ctk.BooleanVar(value=bool(s["save_cover"]))
        self.out_dir = ctk.StringVar(value=str(s["output_dir"]))
        self.artist = ctk.StringVar(value=str(s["artist"]))
        self.album = ctk.StringVar(value=str(s["album"]))
        self.filter = ctk.StringVar()
        self.watch_on = ctk.BooleanVar()

        self.tracks: dict[str, core.Track] = {}
        self.checked: dict[str, ctk.BooleanVar] = {}
        self.state_of: dict[str, tuple[str, str]] = {}
        self.rows: dict[str, tuple] = {}
        self.cover: bytes | None = None
        self.watcher = None
        self.busy = False
        self.importing = 0
        self.cancel = threading.Event()
        # Luồng phụ không được đụng vào tkinter; chúng gửi việc qua hàng đợi này.
        self.calls: queue.Queue = queue.Queue()

        self._build()
        self.filter.trace_add("write", lambda *_: self.render())
        self.render()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(60, self._pump)
        self.after(1500, self._watch_tick)
        if not core.find_ffmpeg():
            self.status("Chưa có ffmpeg: chỉ xuất được cùng định dạng với file gốc.", WARN)

    # ---------- Giao diện ----------
    def _button(self, parent, text, command, width=100, main=False, **kw):
        style = dict(fg_color=PINK, hover_color=PINK_DARK) if main else dict(
            fg_color="transparent", hover_color=GREY, border_width=1, border_color=LINE)
        return ctk.CTkButton(parent, text=text, command=command, width=width, height=30,
                             text_color=TEXT, **{**style, **kw})

    def _entry(self, parent, var, width=140):
        return ctk.CTkEntry(parent, textvariable=var, width=width, height=30, fg_color=FIELD,
                            border_color=LINE, text_color=TEXT)

    def _label(self, parent, text, color=MUTED, size=12, bold=False, **kw):
        return ctk.CTkLabel(parent, text=text, text_color=color,
                            font=ctk.CTkFont(size=size, weight="bold" if bold else "normal"), **kw)

    def _card(self, row, **grid):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, border_width=1, border_color=LINE)
        card.grid(row=row, column=0, padx=14, pady=6, sticky="nsew", **grid)
        return card

    def _line(self, parent, pady=4):
        line = ctk.CTkFrame(parent, fg_color="transparent")
        line.pack(fill="x", padx=12, pady=pady)
        return line

    def _build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = self._card(0)
        line = self._line(top, (10, 2))
        self._label(line, f"🎵 {core.APP_NAME}", SOFT, 18, True).pack(side="left")
        self._button(line, "Xóa lịch sử", self.clear_history, 90).pack(side="right")
        self.history_label = self._label(line, "")
        self.history_label.pack(side="right", padx=8)

        line = self._line(top)
        self._label(line, "Dán link Suno để mở trang bài hát, rồi bấm Download trên Suno:").pack(side="left")
        self._button(line, "Mở trang bài hát", self.open_links, 130).pack(side="right")
        self._button(line, "📋 Dán", self.paste, 70).pack(side="right", padx=6)
        self.links = ctk.CTkTextbox(top, height=54, fg_color=FIELD, border_width=1,
                                    border_color=LINE, text_color=TEXT)
        self.links.pack(fill="x", padx=12, pady=4)

        line = self._line(top, (4, 10))
        self._button(line, "＋ Thêm file", self.add_files, 110, main=True).pack(side="left")
        self._button(line, "＋ Thêm thư mục", self.add_folder, 120).pack(side="left", padx=6)
        ctk.CTkSwitch(line, text="Tự nhận file mới tải về", variable=self.watch_on,
                      command=self.toggle_watch, progress_color=PINK, text_color=TEXT).pack(side="left", padx=10)
        self._button(line, "Đổi thư mục theo dõi", self.choose_watch, 140).pack(side="right")

        mid = self._card(1)
        line = self._line(mid, (10, 2))
        self.list_label = self._label(line, "", SOFT, 13, True)
        self.list_label.pack(side="left")
        self._entry(line, self.filter, width=220).pack(side="right")
        self._label(line, "🔍 Lọc:").pack(side="right", padx=6)
        line = self._line(mid, 2)
        self._button(line, "✓ Chọn tất cả", lambda: self.select(lambda t: True)).pack(side="left")
        self._button(line, "✗ Bỏ tất cả", lambda: self.select(lambda t: False)).pack(side="left", padx=6)
        self._button(line, "⚡ Bỏ qua bài đã xong",
                     lambda: self.select(lambda t: t not in self.history), 150).pack(side="left")
        self.clear_btn = self._button(line, "Xóa danh sách", self.clear_list)
        self.clear_btn.pack(side="left", padx=6)
        self.count_label = self._label(line, "")
        self.count_label.pack(side="right")
        self.listbox = ctk.CTkScrollableFrame(mid, fg_color=FIELD, corner_radius=8)
        self.listbox.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        opts = self._card(2)
        line = self._line(opts, (10, 4))
        self._label(line, "Định dạng:").pack(side="left", padx=(0, 6))
        ctk.CTkSegmentedButton(line, values=list(FORMAT_LABELS), variable=self.format,
                               selected_color=PINK, selected_hover_color=PINK_DARK,
                               unselected_color=GREY).pack(side="left")
        for text, var in (("Nhúng ảnh bìa", self.embed), ("Lưu ảnh bìa rời", self.save_cover)):
            ctk.CTkCheckBox(line, text=text, variable=var, fg_color=PINK, hover_color=PINK_DARK,
                            text_color=TEXT, checkbox_width=18, checkbox_height=18).pack(side="left", padx=(16, 0))
        line = self._line(opts)
        self._label(line, "Ca sĩ:").pack(side="left")
        self._entry(line, self.artist, width=150).pack(side="left", padx=(6, 12))
        self._label(line, "Album:").pack(side="left")
        self._entry(line, self.album, width=150).pack(side="left", padx=(6, 12))
        self.cover_btn = self._button(line, "🖼 Ảnh bìa chung...", self.choose_cover, 140)
        self.cover_btn.pack(side="left")
        self._label(line, "(để trống = giữ của file gốc)", size=11).pack(side="left", padx=8)
        line = self._line(opts, (4, 10))
        self._label(line, "Thư mục lưu:").pack(side="left")
        self._button(line, "Mở thư mục", self.open_output).pack(side="right")
        self._button(line, "Chọn...", self.choose_output, 70).pack(side="right", padx=6)
        self._entry(line, self.out_dir).pack(side="left", fill="x", expand=True, padx=(6, 0))

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=3, column=0, padx=14, pady=(4, 12), sticky="ew")
        line = ctk.CTkFrame(bottom, fg_color="transparent")
        line.pack(fill="x")
        self.stop_btn = self._button(line, "⛔ Dừng", self.stop, 100, state="disabled")
        self.stop_btn.configure(height=40)
        self.stop_btn.pack(side="right", padx=(8, 0))
        self.start_btn = self._button(line, "", self.start, main=True, font=ctk.CTkFont(size=14, weight="bold"))
        self.start_btn.configure(height=40)
        self.start_btn.pack(side="left", fill="x", expand=True)
        line = ctk.CTkFrame(bottom, fg_color="transparent")
        line.pack(fill="x", pady=(6, 2))
        self.percent = self._label(line, "0%", SOFT)
        self.percent.pack(side="right")
        self.status_label = self._label(line, "Sẵn sàng! Thêm file nhạc để bắt đầu.", anchor="w")
        self.status_label.pack(side="left")
        self.bar = ctk.CTkProgressBar(bottom, height=8, fg_color=GREY, progress_color=PINK)
        self.bar.set(0)
        self.bar.pack(fill="x")

    def status(self, text, color=MUTED):
        text = " ".join(text.split())
        self.status_label.configure(text=text if len(text) < 115 else text[:112] + "...", text_color=color)

    # ---------- Hàng đợi từ luồng phụ ----------
    def _pump(self):
        for _ in range(200):
            try:
                fn, args = self.calls.get_nowait()
            except queue.Empty:
                break
            fn(*args)
        self.after(60, self._pump)

    def _post(self, fn, *args):
        self.calls.put((fn, args))

    # ---------- Link và theo dõi thư mục ----------
    def paste(self):
        try:
            self.links.insert("end", self.clipboard_get().strip() + "\n")
        except TclError:
            self.status("Bộ nhớ tạm đang trống.", WARN)

    def open_links(self):
        urls = core.parse_links(self.links.get("1.0", "end"))
        if not urls:
            self.status("Không thấy link bài hát hoặc playlist Suno hợp lệ.", WARN)
            return
        if len(urls) > 5 and not messagebox.askyesno("Mở nhiều trang", f"Mở {len(urls)} trang trong trình duyệt?"):
            return
        if not self.watch_on.get():
            self.watch_on.set(True)
            self.toggle_watch()
        for url in urls:
            webbrowser.open_new_tab(url)
        self.status(f"Đã mở {len(urls)} trang. Bấm Download trên Suno, app sẽ tự nhận file.", OK)

    def toggle_watch(self):
        if self.watch_on.get():
            folder = Path(self.settings.data["watch_dir"])
            self.watcher = core.FolderWatcher(folder)
            self.status(f"Đang theo dõi: {folder}", OK)
        else:
            self.watcher = None
            self.status("Đã tắt tự nhận file.")

    def choose_watch(self):
        folder = filedialog.askdirectory(title="Thư mục trình duyệt tải về",
                                         initialdir=self.settings.data["watch_dir"])
        if folder:
            self.settings.data["watch_dir"] = folder
            self.watch_on.set(True)
            self.toggle_watch()

    def _watch_tick(self):
        if self.watcher and self.watcher.folder.resolve() != self._output().resolve():
            new = self.watcher.poll()
            if new:
                self.import_paths(new)
        self.after(1500, self._watch_tick)

    # ---------- Danh sách ----------
    def add_files(self):
        self.import_paths([Path(p) for p in filedialog.askopenfilenames(
            title="Chọn file nhạc", filetypes=[("Nhạc", "*.mp3 *.wav *.m4a")])])

    def add_folder(self):
        folder = filedialog.askdirectory(title="Chọn thư mục nhạc")
        if folder:
            found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in core.AUDIO_EXTS)
            if not found:
                self.status("Thư mục này không có file MP3, WAV, M4A.", WARN)
            self.import_paths(found)

    def import_paths(self, paths):
        if not paths:
            return
        self.importing += 1
        self.status(f"Đang đọc {len(paths)} file...")

        def work():
            good, bad = [], []
            for path in paths:
                try:
                    good.append(core.read_track(path))
                except Exception as e:
                    bad.append(f"{path.name}: {e}")
            self._post(self._imported, good, bad)

        threading.Thread(target=work, daemon=True).start()

    def _imported(self, good, bad):
        self.importing -= 1
        new = [t for t in {t.id: t for t in good}.values() if t.id not in self.tracks]
        for t in new:
            self.tracks[t.id] = t
            self.checked[t.id] = ctk.BooleanVar(value=t.id not in self.history)
        self.render()
        text = f"Đã thêm {len(new)} bài."
        if len(good) > len(new):
            text += f" Bỏ {len(good) - len(new)} bài trùng."
        if bad:
            text += f" {len(bad)} file lỗi: {bad[0]}"
        self.status(text, WARN if bad else OK)

    def visible(self):
        needle = self.filter.get().strip().casefold()
        return [t for t in self.tracks.values() if needle in f"{t.title} {t.artist}".casefold()]

    def render(self):
        for child in self.listbox.winfo_children():
            child.destroy()
        self.rows.clear()
        shown = self.visible()
        if not shown:
            text = "Không có bài nào khớp." if self.tracks else \
                "Chưa có bài hát nào. Bấm “Thêm file”, hoặc bật “Tự nhận file mới tải về”."
            self._label(self.listbox, text).pack(pady=30)
        for i, t in enumerate(shown, 1):
            row = ctk.CTkFrame(self.listbox, fg_color=CARD, corner_radius=8)
            row.pack(fill="x", pady=2, padx=2)
            ctk.CTkCheckBox(row, text="", variable=self.checked[t.id], width=24, checkbox_width=18,
                            checkbox_height=18, fg_color=PINK, hover_color=PINK_DARK,
                            command=self.update_counts).pack(side="left", padx=(10, 4), pady=8)
            status = self._label(row, "", size=11, width=90, anchor="e")
            status.pack(side="right", padx=10)
            badge = self._label(row, "✓ ĐÃ XONG", OK, 10)
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, pady=3)
            title = t.title if len(t.title) < 70 else t.title[:67] + "..."
            self._label(info, f"{i}. {title}", TEXT, 12, True, anchor="w", height=18).pack(fill="x")
            detail = "  •  ".join(filter(None, (t.artist, fmt_time(t.duration), t.path.suffix[1:].upper(),
                                                "có ảnh bìa" if t.cover else "")))
            self._label(info, detail, size=10, anchor="w", height=14).pack(fill="x")
            self.rows[t.id] = (status, badge)
            self._paint(t.id)
        self.update_counts()

    def _paint(self, tid):
        if tid not in self.rows:
            return  # đang bị bộ lọc ẩn
        status, badge = self.rows[tid]
        text, color = self.state_of.get(tid, ("Chờ xử lý", MUTED))
        status.configure(text=text, text_color=color)
        if tid in self.history:
            badge.pack(side="right")
        else:
            badge.pack_forget()

    def set_state(self, tid, text, color=MUTED):
        self.state_of[tid] = (text, color)
        self._paint(tid)

    def select(self, rule):
        for t in self.visible():
            self.checked[t.id].set(rule(t.id))
        self.update_counts()

    def selected(self):
        return [t for t in self.tracks.values() if self.checked[t.id].get()]

    def clear_list(self):
        self.tracks.clear()
        self.checked.clear()
        self.state_of.clear()
        self.render()

    def update_counts(self):
        n = len(self.selected())
        self.list_label.configure(text=f"📋 Danh sách bài hát ({len(self.tracks)} bài)")
        self.count_label.configure(text=f"Đã chọn: {n} / {len(self.tracks)} bài")
        self.history_label.configure(text=f"Lịch sử: {len(self.history)} bài")
        if not self.busy:
            self.start_btn.configure(text=f"🚀 XUẤT CÁC BÀI ĐÃ CHỌN ({n})")

    def clear_history(self):
        if len(self.history) and messagebox.askyesno(
                "Xóa lịch sử", f"Xóa {len(self.history)} bài trong lịch sử? File nhạc vẫn giữ nguyên."):
            self.history.clear()
            self.render()

    # ---------- Tùy chọn ----------
    def _output(self) -> Path:
        return Path(self.out_dir.get().strip() or core.default_output_dir()).expanduser()

    def choose_output(self):
        folder = filedialog.askdirectory(title="Chọn thư mục lưu nhạc", initialdir=str(self._output()))
        if folder:
            self.out_dir.set(folder)

    def open_output(self):
        try:
            open_folder(self._output())
        except OSError as e:
            messagebox.showerror("Lỗi", f"Không thể mở thư mục:\n{e}")

    def choose_cover(self):
        if self.cover:
            self.cover = None
            self.cover_btn.configure(text="🖼 Ảnh bìa chung...")
            return
        path = filedialog.askopenfilename(title="Chọn ảnh bìa", filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.webp")])
        if path:
            try:
                self.cover = core.normalize_cover(Path(path).read_bytes())
                self.cover_btn.configure(text="✕ Bỏ ảnh bìa chung")
            except Exception as e:
                messagebox.showerror("Lỗi", f"Không đọc được ảnh:\n{e}")

    # ---------- Xuất nhạc ----------
    def start(self):
        jobs = self.selected()
        if self.busy:
            return
        if not jobs:
            self.status("Hãy chọn ít nhất 1 bài.", WARN)
            return
        done = [t for t in jobs if t.id in self.history]
        if done:
            answer = messagebox.askyesnocancel(
                "Bài đã xuất", f"Có {len(done)}/{len(jobs)} bài đã xuất trước đó.\n\n"
                "Yes: xuất lại tất cả\nNo: chỉ xuất bài mới\nCancel: hủy")
            if answer is None:
                return
            if not answer:
                jobs = [t for t in jobs if t.id not in self.history]
                if not jobs:
                    self.status("Tất cả bài đã chọn đều đã xuất.")
                    return
        out_dir, fmt = self._output(), FORMAT_LABELS[self.format.get()]
        opts = dict(embed_cover=self.embed.get(), save_cover=self.save_cover.get(), cover=self.cover,
                    artist=self.artist.get().strip(), album=self.album.get().strip())
        self.save_settings()
        self.busy = True
        self.cancel.clear()
        self.start_btn.configure(state="disabled", text=f"⏳ Đang xuất {len(jobs)} bài...")
        self.clear_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._progress(0, "Đang bắt đầu...")
        for t in jobs:
            self.set_state(t.id, "Đang chờ")
        threading.Thread(target=self._work, args=(jobs, out_dir, fmt, opts), daemon=True).start()

    def _work(self, jobs, out_dir, fmt, opts):
        ok, errors, begin = 0, [], time.monotonic()
        for i, t in enumerate(jobs):
            if self.cancel.is_set():
                self._post(self.set_state, t.id, "Đã hủy", WARN)
                continue
            self._post(self.set_state, t.id, "Đang xuất...", SOFT)
            last = [0.0]

            def report(p, i=i, t=t):
                now = time.monotonic()
                if p < 1 and now - last[0] < 0.1:
                    return
                last[0] = now
                total = (i + p) / len(jobs)
                eta = f"  •  còn ~{(now - begin) * (1 - total) / total:.0f}s" if total > 0.02 and total < 1 else ""
                self._post(self._progress, total, f"[{i + 1}/{len(jobs)}] {t.title[:60]}{eta}")

            try:
                core.process_track(t, out_dir, fmt, progress=report, cancel=self.cancel, **opts)
            except core.Cancelled:
                self._post(self.set_state, t.id, "Đã hủy", WARN)
            except Exception as e:
                errors.append(f"{t.title}: {e}")
                self._post(self.set_state, t.id, "✗ Lỗi", ERR)
            else:
                ok += 1
                self._post(self._track_done, t, fmt)
        self._post(self._finished, ok, len(jobs), errors, out_dir)

    def _track_done(self, track, fmt):
        try:
            self.history.add(track, fmt)
        except OSError as e:
            self.status(f"Không ghi được lịch sử: {e}", WARN)
        self.set_state(track.id, f"✓ Xong ({fmt.upper()})", OK)
        self.update_counts()

    def _progress(self, value, text):
        self.bar.set(value)
        self.percent.configure(text=f"{value * 100:.0f}%")
        self.status(text)

    def _finished(self, ok, total, errors, out_dir):
        self.busy = False
        self.start_btn.configure(state="normal")
        self.clear_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled", text="⛔ Dừng")
        self.update_counts()
        if errors:
            self.status(f"Xong {ok}/{total}, {len(errors)} bài lỗi. {errors[-1]}", ERR)
        elif ok < total:
            self.status(f"Đã dừng. Hoàn tất {ok}/{total} bài.", WARN)
        else:
            self.status(f"🎉 Đã xuất xong {ok} bài! Lưu tại: {out_dir}", OK)

    def stop(self):
        self.cancel.set()
        self.stop_btn.configure(state="disabled", text="Đang dừng...")

    def save_settings(self):
        self.settings.data.update(
            output_dir=self.out_dir.get(), format=self.format.get(), embed_cover=self.embed.get(),
            save_cover=self.save_cover.get(), artist=self.artist.get(), album=self.album.get())
        try:
            self.settings.save()
        except OSError as e:
            self.status(f"Không lưu được cài đặt: {e}", WARN)

    def close(self):
        if self.busy and not messagebox.askyesno("Đang xuất nhạc", "Dừng và thoát?"):
            return
        self.cancel.set()
        self.save_settings()
        self.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    App().mainloop()
