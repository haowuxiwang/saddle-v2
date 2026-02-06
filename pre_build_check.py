import sys
import os

print("Testing Imports...")
try:
    import ttkbootstrap
    import requests
    import docx
    import openpyxl
    import PIL
    from core.config_manager import ConfigManager
    from core.saddle_engine import SaddleEngine
    from ui.main_window import AppUI
    print("Imports Successful.")
except Exception as e:
    print(f"Import Failed: {e}")
    sys.exit(1)

print("Testing Instantiation...")
try:
    cm = ConfigManager()
    engine = SaddleEngine(cm)
    # UI requires tk root, skipping headless check for UI class fully
    print("Core classes instantiated.")
except Exception as e:
    print(f"Instantiation Failed: {e}")
    sys.exit(1)

print("Pre-build check passed.")
