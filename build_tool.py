import argparse
import os
import shutil
import PyInstaller.__main__


def _safe_rmtree(path):
    try:
        shutil.rmtree(path)
    except Exception as e:
        print(f"Skip removing {path}: {e}")


def _safe_unlink(path):
    try:
        os.unlink(path)
    except Exception as e:
        print(f"Skip removing {path}: {e}")


def _clean_output(clean_mode, dist_dir, work_dir, target_output):
    if clean_mode in {"all", "build", "keep"} and os.path.exists(work_dir):
        _safe_rmtree(work_dir)
    if clean_mode in {"all", "dist"} and os.path.exists(dist_dir):
        _safe_rmtree(dist_dir)
        return
    if clean_mode == "keep" and os.path.exists(dist_dir):
        keep_name = os.path.basename(target_output)
        for entry in os.listdir(dist_dir):
            entry_path = os.path.join(dist_dir, entry)
            if entry == keep_name:
                continue
            if os.path.isdir(entry_path):
                _safe_rmtree(entry_path)
            else:
                _safe_unlink(entry_path)


def _resolve_output(dist_dir, mode, name):
    if mode == "onefile":
        return os.path.join(dist_dir, f"{name}.exe")
    return os.path.join(dist_dir, name)


def build_exe(mode, clean_mode, dist_dir, work_dir):
    print("Building Saddle...")
    print("This may take a few minutes...")
    extra_data_args = []
    try:
        import tkinterdnd2

        tkdnd_dir = os.path.join(os.path.dirname(tkinterdnd2.__file__), "tkdnd")
        if os.path.exists(tkdnd_dir):
            extra_data_args.append(f"--add-data={tkdnd_dir};tkinterdnd2\\tkdnd")
    except Exception:
        pass

    dist_dir = os.path.abspath(dist_dir)
    work_dir = os.path.abspath(work_dir)
    output_path = _resolve_output(dist_dir, mode, "Saddle")
    _clean_output(clean_mode, dist_dir, work_dir, output_path)

    args = [
        "main.py",
        "--name=Saddle",
        "--noconsole",
        "--clean",
        "--paths=.",
        f"--distpath={dist_dir}",
        f"--workpath={work_dir}",
        "--hidden-import=ttkbootstrap",
        "--hidden-import=PIL",
        "--hidden-import=docx",
        "--hidden-import=openpyxl",
        "--hidden-import=fitz",
        "--hidden-import=tkinterdnd2",
        "--hidden-import=requests",
        "--hidden-import=urllib3",
        "--collect-all=fitz",
        "--collect-all=tkinterdnd2",
        "--collect-all=ttkbootstrap",
        "--hidden-import=ui",
        "--hidden-import=ui.main_window",
        "--hidden-import=core",
        "--hidden-import=core.config_manager",
        "--hidden-import=core.saddle_engine",
        "--exclude-module=torch",
        "--exclude-module=torchvision",
        "--exclude-module=torchaudio",
        "--exclude-module=transformers",
        "--exclude-module=paddle",
        "--exclude-module=paddleocr",
        "--exclude-module=cv2",
        "--exclude-module=scipy",
        "--exclude-module=sklearn",
        "--exclude-module=pandas",
        "--exclude-module=pytest",
        "--exclude-module=numpy",
        "--exclude-module=cryptography",
        "--exclude-module=pywin32",
        "--exclude-module=Pythonwin",
        "--exclude-module=win32com",
        "--exclude-module=win32ui",
        "--exclude-module=PySide6",
        "--exclude-module=PyQt5",
        "--exclude-module=PyQt6",
        "--exclude-module=setuptools",
        "--exclude-module=pip",
        "--add-data=ui;ui",
        "--add-data=core;core",
    ] + extra_data_args
    if mode == "onefile":
        args.append("--onefile")

    try:
        PyInstaller.__main__.run(args)
        print(f"Build success! Output is in {output_path}")
    except Exception as e:
        print(f"Build failed: {e}")


def _parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["onedir", "onefile"], default="onedir")
    parser.add_argument(
        "--clean",
        choices=["none", "build", "dist", "all", "keep"],
        default="keep",
    )
    parser.add_argument("--dist-dir", default="dist")
    parser.add_argument("--work-dir", default="build")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    build_exe(
        mode=args.mode,
        clean_mode=args.clean,
        dist_dir=args.dist_dir,
        work_dir=args.work_dir,
    )
