import ttkbootstrap as ttk
from ui.main_window import AppUI
from core.config_manager import ConfigManager
from core.saddle_engine import SaddleEngine
from unittest.mock import MagicMock

try:
    print("Initializing Root...")
    # Initialize UI
    root = ttk.Window(themename="cosmo")
    
    print("Initializing Mocks...")
    config = MagicMock(spec=ConfigManager)
    config.api_url = ""
    config.api_token = ""
    config.custom_output_enabled = False
    config.custom_output_dir = ""
    config.model_name = ""
    engine = MagicMock(spec=SaddleEngine)
    
    print("Initializing AppUI...")
    app = AppUI(root, config, engine)
    
    print("AppUI initialized successfully.")
    # Don't run mainloop to avoid blocking, just checking __init__
    root.quit()
except Exception as e:
    print(f"FAILED: {e}")
    import traceback
    traceback.print_exc()
