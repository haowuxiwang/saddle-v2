import sys
import os
# Add current directory to path
sys.path.append(os.getcwd())

try:
    from core.config_manager import ConfigManager
    from core.layout_engine import LayoutEngine
    # We can't instantiate AppUI because it requires tk root which fails in headless
    # But we can import it
    from ui.main_window import AppUI
    
    cm = ConfigManager()
    le = LayoutEngine(cm)
    
    print("Imports and Core Instantiation successful")
except Exception as e:
    print(f"FAILED: {e}")
    import traceback
    traceback.print_exc()
