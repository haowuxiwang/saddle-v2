import ttkbootstrap as ttk
from core.config_manager import ConfigManager
from core.saddle_engine import SaddleEngine
from ui.main_window import AppUI
import sys
import os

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
    
    # Initialize UI
    root = ttk.Window(themename="cosmo")
    
    # Set Icon if exists
    # icon_path = os.path.join(os.path.dirname(__file__), 'icon.ico')
    # if os.path.exists(icon_path):
    #     root.iconbitmap(icon_path)
        
    app = AppUI(root, config, engine)
    
    root.mainloop()

if __name__ == "__main__":
    main()
