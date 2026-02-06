import PyInstaller.__main__
import os
import shutil

def build_exe():
    print("Building Saddle...")
    print("This may take a few minutes...")

    # Define PyInstaller arguments
    args = [
        'main.py',
        '--name=Saddle',
        '--onefile',
        '--noconsole',
        '--clean',
        '--hidden-import=ttkbootstrap',
        '--hidden-import=PIL',
        '--hidden-import=docx',
        '--hidden-import=openpyxl',
        # Add data if needed
        # '--add-data=path/to/data;dest_folder' 
    ]

    # Run PyInstaller
    try:
        PyInstaller.__main__.run(args)
        print("Build success! Executable is in dist/Saddle.exe")
    except Exception as e:
        print(f"Build failed: {e}")

if __name__ == "__main__":
    # Clean previous build
    if os.path.exists("build"):
        shutil.rmtree("build")
    if os.path.exists("dist"):
        shutil.rmtree("dist")
    
    build_exe()
