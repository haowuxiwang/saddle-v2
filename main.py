import ttkbootstrap as ttk
import sys
import os
from core.config_manager import ConfigManager
from core.saddle_engine import SaddleEngine
try:
    from ui.main_window import AppUI
except ModuleNotFoundError:
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(__file__))
    ui_dir = os.path.join(base_dir, "ui")
    if ui_dir not in sys.path:
        sys.path.insert(0, ui_dir)
    from main_window import AppUI

def main():
    # Ensure High DPI awareness
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except:
        pass

    # Initialize Logic
    config = ConfigManager()
    engine = SaddleEngine(config)
    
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
    
    root.mainloop()

if __name__ == "__main__":
    main()
