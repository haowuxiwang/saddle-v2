import ttkbootstrap as ttk
from ttkbootstrap.constants import *

try:
    root = ttk.Window(themename="cosmo")
    # This line triggers the error reported by user
    lf = ttk.LabelFrame(root, text="Test", padding=10)
    lf.pack()
    print("LabelFrame created successfully")
    root.quit()
except Exception as e:
    print(f"Error: {e}")
