import ttkbootstrap as ttk
import sys
import os
import logging
from core.config_manager import ConfigManager
from core.saddle_engine import SaddleEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)

def _load_app_ui():
    try:
        from ui.main_window import AppUI as LoadedAppUI
    except ModuleNotFoundError:
        base_dir = getattr(sys, "_MEIPASS", os.path.dirname(__file__))
        ui_dir = os.path.join(base_dir, "ui")
        if ui_dir not in sys.path:
            sys.path.insert(0, ui_dir)
        from main_window import AppUI as LoadedAppUI
    return LoadedAppUI

AppUI = _load_app_ui()

def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    config = ConfigManager()
    engine = SaddleEngine(config)
    
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(__file__))
    tkdnd_candidates = [
        os.path.join(base_dir, "tkinterdnd2", "tkdnd"),
        os.path.join(base_dir, "tkdnd")
    ]
    for cand in tkdnd_candidates:
        if os.path.exists(cand):
            os.environ.setdefault("TKDND_LIBRARY", cand)
            break

    try:
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
        ttk.Style(theme="cosmo")
    except Exception:
        root = ttk.Window(themename="cosmo")
    
    # Set Icon if exists
    # icon_path = os.path.join(os.path.dirname(__file__), 'icon.ico')
    # if os.path.exists(icon_path):
    #     root.iconbitmap(icon_path)
        
    app = AppUI(root, config, engine)

    def on_closing():
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()

if __name__ == "__main__":
    main()
