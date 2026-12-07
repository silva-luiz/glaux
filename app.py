"""Glaux - real-time English/Spanish -> Brazilian Portuguese captions, 100% local.

Listens to the computer's audio output (Teams, Zoom, Meet, YouTube...) and shows Portuguese
captions in an always-on-top window. Runs on Windows and macOS.

The UI text is in Portuguese on purpose: it is written for Portuguese speakers.
"""
import argparse
import logging
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

from audio import IS_MAC, IS_WINDOWS, AudioCapture, Segmenter, list_capture_devices
from engine import LANG_NAMES, Engine
from paths import ASSETS, data_dir
from vocabulary import load_terms, parse_terms, save_terms

APP_NAME = "Glaux"
FONT = "Segoe UI" if IS_WINDOWS else "Helvetica Neue" if IS_MAC else "DejaVu Sans"
BG, FG, ORIG_FG, PARTIAL_FG, STATUS_FG, TAG_FG = "#111418", "#f5f5f5", "#8a929c", "#7fb3e0", "#9aa3ad", "#f5b234"
BTN_BG, BTN_HOVER = "#222831", "#3a4552"


HISTORY_MAX = 500


def apply_final(history: list, entry: tuple, replaces: int | None) -> list:
    """Adds a finished caption to the history. `entry` = (time, language, original, portuguese, seg_id).
    If `replaces` is the seg_id of the last caption (a sentence that a short pause had cut was
    joined), that caption is swapped for the joined one, keeping its time; otherwise it is added."""
    if replaces is not None and history and history[-1][4] == replaces:
        return history[:-1] + [(history[-1][0], *entry[1:])]
    return (history + [entry])[-HISTORY_MAX:]


class FlatButton(tk.Label):
    """Label-based button. Native tk.Button/OptionMenu ignore background colours on macOS,
    which would make white text unreadable, so we draw our own."""

    def __init__(self, parent, text, command):
        super().__init__(parent, text=text, bg=BTN_BG, fg=FG, font=(FONT, 9), padx=8, pady=2, cursor="hand2")
        self.command = command
        self.bind("<Button-1>", lambda e: self.command(e))
        self.bind("<Enter>", lambda e: self.config(bg=BTN_HOVER))
        self.bind("<Leave>", lambda e: self.config(bg=BTN_BG))


class App:
    def __init__(self, root: tk.Tk, args):
        self.root, self.args = root, args
        self.ui_q: queue.Queue = queue.Queue()
        self.history: list[tuple[str, str, str, str, int]] = []  # (time, language, original, portuguese, seg_id)
        self.partial = ("", "", "")                          # (language, original, portuguese)
        self.font_size = args.font
        self.show_orig = not args.hide_original
        self.segmenter = None

        root.title(f"{APP_NAME} — tradutor simultâneo")
        self._set_icon()
        w = 960
        root.geometry(f"{w}x260+{(root.winfo_screenwidth() - w) // 2}+{root.winfo_screenheight() - 340}")
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        root.attributes("-alpha", args.alpha)

        # --- top bar ---
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(bar, text="🦉 Glaux", bg=BG, fg=TAG_FG, font=(FONT, 10, "bold")).pack(side="left", padx=(0, 8))
        self.status = tk.Label(bar, text="Iniciando…", bg=BG, fg=STATUS_FG, anchor="w", font=(FONT, 9))
        self.status.pack(side="left", fill="x", expand=True)
        self.meter = tk.Canvas(bar, width=60, height=8, bg=BTN_BG, highlightthickness=0)
        self.meter.pack(side="left", padx=6)

        self.lang_btn = FlatButton(bar, f"Idioma: {LANG_NAMES[args.lang]} ▾", self._open_lang_menu)
        self.lang_menu = tk.Menu(root, tearoff=0)
        for code, name in LANG_NAMES.items():
            self.lang_menu.add_command(label=name, command=lambda c=code: self.change_language(c))
        self.pause_btn = FlatButton(bar, "⏸ Pausar", lambda e: self.toggle_pause())
        self.orig_btn = FlatButton(bar, self._orig_label(), lambda e: self.toggle_original())
        buttons = [self.lang_btn, self.pause_btn, self.orig_btn,
                   FlatButton(bar, "A−", lambda e: self.zoom(-2)), FlatButton(bar, "A+", lambda e: self.zoom(2)),
                   FlatButton(bar, "Nomes", lambda e: self.edit_vocabulary()),
                   FlatButton(bar, "Limpar", lambda e: self.clear()), FlatButton(bar, "Salvar", lambda e: self.save())]
        for b in buttons:
            b.pack(side="left", padx=2)

        # --- captions ---
        self.text = tk.Text(root, bg=BG, fg=FG, wrap="word", relief="flat", padx=12, pady=8,
                            highlightthickness=0, cursor="arrow")
        self.text.pack(fill="both", expand=True)
        self._apply_fonts()

        # --- pipeline: capture -> segmenter -> engine (whisper + translation) -> ui_q -> poll() ---
        self.vocab_file = data_dir() / "vocabulario.txt"
        self.engine = Engine(self.on_result, self.on_status, language=args.lang,
                             threads=args.threads, model=args.model, vocabulary=load_terms(self.vocab_file))
        try:
            self.capture = AudioCapture(args.device)
        except Exception as e:  # typically: BlackHole not installed on macOS
            self.capture = None
            self._show_error(e)
        else:
            self.segmenter = Segmenter(self.capture.out, self.engine.submit, silence_end=args.pause)
            self.engine.start()
            self.capture.start()
            self.segmenter.start()

        root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()

    def _set_icon(self):
        png = ASSETS / "glaux.png"
        if png.exists():
            self._icon_img = tk.PhotoImage(file=str(png))  # keep a reference or Tk drops it
            self.root.iconphoto(True, self._icon_img)
        if IS_WINDOWS and (ASSETS / "glaux.ico").exists():
            self.root.iconbitmap(default=str(ASSETS / "glaux.ico"))

    def _show_error(self, err):
        self.status.config(text="Não foi possível capturar o áudio.")
        hint = ("No Mac, instale o BlackHole 2ch e crie um Dispositivo de Saída Múltipla "
                "(passo a passo no README).") if IS_MAC else "Rode com --list-devices e escolha um com --device."
        self.text.insert("end", f"Erro de áudio: {err}\n\n{hint}", "orig")
        self.text.config(state="disabled")

    # --- called from worker threads: only enqueue; Tk widgets are updated in poll() ---
    def on_result(self, kind, seg_id, lang, orig, pt, secs, replaces=None):
        self.ui_q.put(("result", kind, seg_id, lang, orig, pt, secs, replaces))

    def on_status(self, msg):
        self.ui_q.put(("status", msg))

    def poll(self):
        changed = False
        while True:
            try:
                item = self.ui_q.get_nowait()
            except queue.Empty:
                break
            if item[0] == "status":
                self.status.config(text=item[1])
                continue
            _, kind, seg_id, lang, orig, pt, secs, replaces = item
            if kind == "final":
                self.partial = ("", "", "")
                if orig:
                    self.history = apply_final(
                        self.history, (datetime.now().strftime("%H:%M:%S"), lang, orig, pt, seg_id), replaces)
                    # secs = from the end of the sentence (pause detected) to the caption being ready
                    self.status.config(text=f"Ouvindo {LANG_NAMES[lang].lower()}… "
                                            f"(legenda {secs:.1f}s após a pausa)")
            else:
                self.partial = (lang, orig, pt)
            changed = True
        if changed:
            self.redraw()
        if self.segmenter:
            lvl = min(1.0, self.segmenter.level * 12)
            self.meter.delete("all")
            self.meter.create_rectangle(0, 0, int(60 * lvl), 8, fill="#4caf50", width=0)
        self.root.after(50, self.poll)

    def redraw(self):
        t = self.text
        t.config(state="normal")
        t.delete("1.0", "end")
        for _, lang, orig, pt, _ in self.history[-30:]:
            self._insert(lang, orig, pt, "pt")
            t.insert("end", "\n\n")
        lang, orig, pt = self.partial
        if pt:
            self._insert(lang, orig, pt + " …", "partial")
        t.config(state="disabled")
        t.see("end")

    def _insert(self, lang, orig, pt, style):
        if self.show_orig:
            self.text.insert("end", f"{lang.upper()}  ", "tag")
            self.text.insert("end", orig + "\n", "orig")
        self.text.insert("end", pt, style)

    def _apply_fonts(self):
        small = max(8, self.font_size - 6)
        self.text.tag_config("pt", font=(FONT, self.font_size, "bold"), foreground=FG)
        self.text.tag_config("orig", font=(FONT, small), foreground=ORIG_FG)
        self.text.tag_config("tag", font=(FONT, small, "bold"), foreground=TAG_FG)
        self.text.tag_config("partial", font=(FONT, self.font_size, "italic"), foreground=PARTIAL_FG)

    # --- toolbar actions ---
    def _open_lang_menu(self, event):
        w = event.widget
        self.lang_menu.tk_popup(w.winfo_rootx(), w.winfo_rooty() + w.winfo_height())

    def change_language(self, code):
        self.engine.set_language(code)
        self.lang_btn.config(text=f"Idioma: {LANG_NAMES[code]} ▾")
        self.status.config(text=f"Idioma: {LANG_NAMES[code]}")

    def _orig_label(self):
        return ("☑" if self.show_orig else "☐") + " Original"

    def toggle_original(self):
        self.show_orig = not self.show_orig
        self.orig_btn.config(text=self._orig_label())
        self.redraw()

    def zoom(self, d):
        self.font_size = max(10, min(48, self.font_size + d))
        self._apply_fonts()

    def toggle_pause(self):
        if not self.segmenter:
            return
        self.segmenter.paused = not self.segmenter.paused
        self.pause_btn.config(text="▶ Retomar" if self.segmenter.paused else "⏸ Pausar")
        self.status.config(text="Pausado." if self.segmenter.paused else "Ouvindo…")

    def clear(self):
        self.history, self.partial = [], ("", "", "")
        self.redraw()

    def edit_vocabulary(self):
        """Names and terms of the user's meetings: Whisper is hinted with them and the translation
        keeps them as they are (vocabulary.py). Saved in vocabulario.txt, applied right away."""
        if getattr(self, "_vocab_win", None) and self._vocab_win.winfo_exists():
            self._vocab_win.lift()
            return
        win = self._vocab_win = tk.Toplevel(self.root, bg=BG, padx=12, pady=10)
        win.title(f"{APP_NAME} — nomes e termos")
        win.attributes("-topmost", True)  # the caption window is on top too
        win.transient(self.root)
        tk.Label(win, text="Nomes e termos das suas reuniões, um por linha:\n"
                           "pessoas, empresas, produtos, sistemas, siglas.",
                 bg=BG, fg=FG, justify="left", font=(FONT, 10)).pack(anchor="w")
        tk.Label(win, text="O Glaux passa a reconhecer essas palavras e não as traduz.\n"
                           "Liste só o que aparece nas reuniões: uma lista enxuta funciona melhor.",
                 bg=BG, fg=STATUS_FG, justify="left", font=(FONT, 9)).pack(anchor="w", pady=(2, 6))
        box = tk.Text(win, width=40, height=12, bg=BTN_BG, fg=FG, insertbackground=FG,
                      relief="flat", font=(FONT, 11), padx=6, pady=4)
        box.pack(fill="both", expand=True)
        box.insert("1.0", "\n".join(load_terms(self.vocab_file)))
        box.focus_set()

        def save(_e=None):
            terms = parse_terms(box.get("1.0", "end"))
            try:
                save_terms(self.vocab_file, terms)
            except OSError as err:
                self.status.config(text=f"Não foi possível salvar a lista: {err}")
                return
            self.engine.set_vocabulary(terms)
            self.status.config(text=f"Lista salva: {len(terms)} nome(s) e termo(s).")
            win.destroy()

        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", pady=(8, 0))
        FlatButton(row, "Cancelar", lambda e: win.destroy()).pack(side="right", padx=2)
        FlatButton(row, "Salvar lista", save).pack(side="right", padx=2)

    def save(self):
        if not self.history:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", initialdir=str(default_save_dir()), initialfile=f"glaux_{datetime.now():%Y-%m-%d_%H%M}.txt",
            filetypes=[("Texto", "*.txt")])
        if path:
            Path(path).write_text(
                "\n\n".join(f"[{h}]\n{lang.upper()}: {orig}\nPT: {pt}" for h, lang, orig, pt, _ in self.history),
                encoding="utf-8")
            self.status.config(text=f"Salvo em {path}")

    def close(self):
        if self.segmenter:
            self.segmenter.stop()
        self.engine.stop()
        try:
            if self.capture:
                self.capture.stop()
        finally:
            self.root.destroy()


def rotate_log(log_file: Path) -> Path:
    """Keeps the previous session's log as glaux.prev.log and returns the file to log to.
    If the log is locked (another Glaux still running), logs to a per-process file instead."""
    try:
        if log_file.exists():
            log_file.replace(log_file.with_name("glaux.prev.log"))
        return log_file
    except OSError:
        return log_file.with_name(f"glaux.{os.getpid()}.log")


_instance_handles = []  # keeps the mutex handles open for the life of the process


def acquire_single_instance(name: str = "Glaux.SingleInstance") -> bool:
    """False if another Glaux already holds the named mutex (Windows). The installer's
    AppMutex uses the same name, so it can ask the user to close Glaux before (un)installing."""
    if not IS_WINDOWS:
        return True
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    _instance_handles.append(handle)
    return True


def default_save_dir() -> Path:
    """Documents if it exists, else the home folder (never the install folder)."""
    docs = Path.home() / "Documents"
    return docs if docs.is_dir() else Path.home()


def setup_logging():
    """Logs to glaux.log in the data folder (see paths.data_dir).
    The app runs without a console (pythonw), so without
    this an exception in a background thread would silently stop that thread.
    The previous session's log is kept as glaux.prev.log, so a problem can still be diagnosed
    after the app was reopened."""
    log_file = rotate_log(data_dir() / "glaux.log")
    logging.basicConfig(
        filename=log_file, filemode="w", level=logging.INFO, encoding="utf-8",
        format="%(asctime)s.%(msecs)03d %(threadName)-10s %(levelname)-5s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("glaux")
    threading.excepthook = lambda a: log.critical(
        "thread %s crashed", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    sys.excepthook = lambda t, v, tb: log.critical("uncaught exception", exc_info=(t, v, tb))


def main():
    if not acquire_single_instance():
        root = tk.Tk()
        root.withdraw()
        from tkinter import messagebox
        messagebox.showinfo(APP_NAME, "O Glaux já está aberto.")
        return
    setup_logging()
    ap = argparse.ArgumentParser(description="Glaux - real-time English/Spanish -> Brazilian Portuguese captions (local)")
    ap.add_argument("--lang", default="auto", choices=list(LANG_NAMES),
                    help="language spoken in the call: auto (default), en, es")
    ap.add_argument("--model", help="advanced: force a Whisper size (default: base). "
                                    "Bigger ones (small, medium) are more accurate but too slow on most CPUs")
    ap.add_argument("--threads", type=int, help="CPU threads for Whisper (default: one per physical core)")
    ap.add_argument("--device", type=int, help="capture device index (see --list-devices)")
    ap.add_argument("--list-devices", action="store_true", help="list capture devices and exit")
    ap.add_argument("--pause", type=float, default=0.5, help="seconds of silence that end a sentence")
    ap.add_argument("--font", type=int, default=18, help="caption font size")
    ap.add_argument("--alpha", type=float, default=0.9, help="window opacity (0.3-1.0)")
    ap.add_argument("--hide-original", action="store_true", help="show only the Portuguese translation")
    args = ap.parse_args()

    if args.list_devices:
        for idx, name in list_capture_devices():
            print(f"{idx:3d}  {name}")
        return

    if IS_WINDOWS:
        # Makes the taskbar show Glaux's icon instead of the Python icon.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Glaux.LiveTranslator")
    root = tk.Tk()
    root.report_callback_exception = lambda t, v, tb: logging.getLogger("glaux").critical(
        "UI callback error", exc_info=(t, v, tb))
    App(root, args)
    root.mainloop()


if __name__ == "__main__":
    main()
