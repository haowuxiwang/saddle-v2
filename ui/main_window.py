import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from ttkbootstrap.scrolled import ScrolledText
from ttkbootstrap.dialogs import Messagebox
from tkinter import filedialog
import threading
import queue
import os
from pathlib import Path

class AppUI:
    """
    Saddle OCR Converter UI
    Designed with a "Sidebar + Main Panel" layout for a professional, modern aesthetic.
    Features a clean color palette, consistent spacing, and intuitive hierarchy.
    """
    
    # --- Design Constants ---
    COLOR_PRIMARY = "#0078D4"    # Professional Blue
    COLOR_SUCCESS = "#107C10"    # Action Green
    COLOR_DANGER  = "#D13438"    # Error Red
    COLOR_BG_MAIN = "#F8F8F8"    # Light Gray (Main Panel)
    COLOR_BG_SIDE = "#F0F0F0"    # Slightly Darker Gray (Sidebar)
    COLOR_TEXT    = "#333333"    # Dark Gray Text
    
    FONT_TITLE    = ("Segoe UI Semibold", 18)
    FONT_HEADER   = ("Segoe UI Semibold", 14)
    FONT_LABEL    = ("Segoe UI", 10)
    FONT_BUTTON   = ("Segoe UI Semibold", 10)
    FONT_MONO     = ("Consolas", 9)
    FONT_STATUS   = ("Segoe UI Semibold", 9)

    def __init__(self, root, config_manager, engine):
        self.root = root
        self.config = config_manager
        self.engine = engine
        
        # --- UI State Variables ---
        self.api_url = ttk.StringVar(value=self.config.api_url)
        self.api_token = ttk.StringVar(value=self.config.api_token)
        self.model_name = ttk.StringVar(value=self.config.model_name)
        self.input_path = ttk.StringVar()
        self.output_dir = ttk.StringVar()
        self.custom_output_enabled = ttk.BooleanVar(value=self.config.custom_output_enabled)
        self.custom_output_dir = ttk.StringVar(value=self.config.custom_output_dir)
        self.output_format = ttk.StringVar(value="Word")
        self.debug_mode = ttk.BooleanVar(value=False)
        self.tasks = {}
        self.last_output_dir = None
        
        # --- Thread Communication ---
        self.msg_queue = queue.Queue()
        
        # --- Setup UI ---
        self._setup_window()
        self._apply_styles()
        self._build_layout()
        
        # --- Start Event Listener ---
        self._start_queue_listener()
        
        # Connect logging immediately
        self.engine.set_log_callback(self._log)
        
        # Schedule first-run check
        self.root.after(500, self._check_first_run)

    def _check_first_run(self):
        """Prompt user to configure API on first run if missing"""
        if not self.api_url.get() or not self.api_token.get():
            Messagebox.show_info(
                "Welcome", 
                "欢迎使用 Saddle OCR！\n\n为了正常使用本工具，请先点击“设置”填写 API URL 和 Access Token。\n\nPlease configure API settings to start."
            )
            # Optionally open settings automatically
            self._open_settings()

    def _setup_window(self):
        """Configure main window properties"""
        self.root.title("Saddle - Intelligent OCR Converter")
        self.root.geometry("900x650") # Wider aspect ratio for sidebar layout
        self.root.minsize(800, 600)
        
        # Center the window
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x_cordinate = int((screen_width/2) - (900/2))
        y_cordinate = int((screen_height/2) - (650/2))
        self.root.geometry(f"900x650+{x_cordinate}+{y_cordinate}")

    def _apply_styles(self):
        """Define custom styles to match the design vision"""
        style = ttk.Style()
        
        # Configure Colors (using closest standard themes or overrides)
        # Note: ttkbootstrap handles themes globally, but we can configure specific styles
        
        # Custom Label Styles
        style.configure("Title.TLabel", font=self.FONT_TITLE, foreground=self.COLOR_PRIMARY, background=self.COLOR_BG_SIDE)
        style.configure("Header.TLabel", font=self.FONT_HEADER, foreground=self.COLOR_PRIMARY, background=self.COLOR_BG_MAIN)
        style.configure("Normal.TLabel", font=self.FONT_LABEL, foreground=self.COLOR_TEXT)
        
        # Custom Frame Styles
        style.configure("Sidebar.TFrame", background=self.COLOR_BG_SIDE)
        style.configure("Main.TFrame", background=self.COLOR_BG_MAIN)
        
        # Ensure TLabelframe uses the correct background
        style.configure("Main.TLabelframe", background=self.COLOR_BG_MAIN, bordercolor="#E0E0E0")
        style.configure("Main.TLabelframe.Label", background=self.COLOR_BG_MAIN, foreground=self.COLOR_PRIMARY, font=self.FONT_HEADER)

        # Action Button Style (Custom Success)
        # We'll use the standard 'success' bootstyle but ensure font is set
        style.configure("Success.TButton", font=self.FONT_BUTTON)
        style.configure("Primary.Outline.TButton", font=self.FONT_BUTTON)

    def _build_layout(self):
        """Construct the Sidebar + Main Panel layout"""
        
        # Use a container to hold the two main panels
        container = ttk.Frame(self.root, style="Main.TFrame")
        container.pack(fill=BOTH, expand=YES)
        
        self._build_topbar(container)
        
        self.main_panel = ttk.Frame(container, style="Main.TFrame")
        self.main_panel.pack(fill=BOTH, expand=YES, padx=30, pady=(10, 30))
        
        self._build_main_panel()

    def _build_topbar(self, parent):
        topbar = ttk.Frame(parent, style="Main.TFrame")
        topbar.pack(fill=X, padx=30, pady=(20, 5))
        
        title_box = ttk.Frame(topbar, style="Main.TFrame")
        title_box.pack(side=LEFT)
        ttk.Label(title_box, text="Saddle OCR", font=self.FONT_TITLE, foreground=self.COLOR_PRIMARY, background=self.COLOR_BG_MAIN).pack(anchor=W)
        ttk.Label(title_box, text="智能识别与导出", font=("Segoe UI", 9), foreground="#666666", background=self.COLOR_BG_MAIN).pack(anchor=W)
        
        actions = ttk.Frame(topbar, style="Main.TFrame")
        actions.pack(side=RIGHT)
        ttk.Checkbutton(actions, text="调试模式", variable=self.debug_mode, command=self._toggle_debug_panel, bootstyle="secondary").pack(side=LEFT, padx=(0, 8))
        ttk.Button(actions, text="⚙️ 设置", command=self._open_settings, bootstyle="secondary-outline").pack(side=LEFT)

    def _build_main_panel(self):
        """Populate the main workspace content"""
        
        # 1. File Processing Section
        section_file = ttk.Frame(self.main_panel, style="Main.TFrame")
        section_file.pack(fill=X, pady=(0, 30))
        
        ttk.Label(section_file, text="File Processing", style="Header.TLabel").pack(anchor=W, pady=(0, 15))
        
        drop_frame = ttk.Frame(section_file, style="Main.TFrame")
        drop_frame.pack(fill=X, pady=(0, 10))
        
        self.drop_area = ttk.Frame(drop_frame, style="Main.TFrame", relief="solid", borderwidth=1)
        self.drop_area.pack(fill=X, ipady=20)
        ttk.Label(self.drop_area, text="拖拽文件到这里，或点击添加", font=("Segoe UI Semibold", 11), foreground=self.COLOR_PRIMARY, background=self.COLOR_BG_MAIN).pack(pady=8)
        ttk.Button(self.drop_area, text="添加文件", command=self._browse_files, bootstyle="primary-outline").pack()
        
        self._setup_drag_and_drop()
        
        ttk.Label(section_file, text="输出目录：默认使用“源目录_ocr”", style="Normal.TLabel", background=self.COLOR_BG_MAIN, foreground="#666666").pack(anchor=W, pady=(6, 0))

        format_row = ttk.Frame(section_file, style="Main.TFrame")
        format_row.pack(fill=X, pady=(10, 0))
        ttk.Label(format_row, text="导出格式：", style="Normal.TLabel", background=self.COLOR_BG_MAIN).pack(side=LEFT)
        self._create_radio_card(format_row, "Word (.docx)", "Word")
        self._create_radio_card(format_row, "Excel (.xlsx)", "Excel")
        self._create_radio_card(format_row, "Text (.txt)", "Txt")
        
        toolbar = ttk.Frame(section_file, style="Main.TFrame")
        toolbar.pack(fill=X, pady=(10, 0))
        ttk.Button(toolbar, text="移除所选", command=self._remove_selected, bootstyle="secondary-outline").pack(side=LEFT)
        ttk.Button(toolbar, text="清空列表", command=self._clear_tasks, bootstyle="secondary-outline").pack(side=LEFT, padx=(8, 0))
        
        # Move Start Button to Toolbar for visibility
        self.convert_btn = ttk.Button(
            toolbar,
            text="开始",
            command=self._start_conversion,
            bootstyle="primary-outline",
            width=12
        )
        self.convert_btn.pack(side=LEFT, expand=YES, padx=10)
        
        self.status_container = ttk.Frame(section_file, style="Main.TFrame")
        self.status_container.pack(fill=X, pady=(10, 5))
        
        self.status_label = ttk.Label(
            self.status_container, 
            text="Status: Ready", 
            font=self.FONT_STATUS, 
            foreground="#666666", 
            background=self.COLOR_BG_MAIN
        )
        self.status_label.pack(side=LEFT)
        
        # Slim Progress Bar
        self.progress = ttk.Progressbar(section_file, mode=INDETERMINATE, bootstyle="success")
        self.progress.pack(fill=X, pady=(0, 10))

        self.task_tree = ttk.Treeview(section_file, columns=("file", "status", "progress", "action"), show="headings")
        self.task_tree.heading("file", text="文件名")
        self.task_tree.heading("status", text="状态")
        self.task_tree.heading("progress", text="进度")
        self.task_tree.heading("action", text="操作")
        self.task_tree.column("file", width=320, anchor=W)
        self.task_tree.column("status", width=120, anchor=CENTER)
        self.task_tree.column("progress", width=90, anchor=CENTER)
        self.task_tree.column("action", width=120, anchor=CENTER)
        self.task_tree.pack(fill=BOTH, expand=YES, pady=(0, 10))
        self.task_tree.bind("<Double-1>", self._on_task_double_click)
        
        self.debug_panel = ttk.Frame(section_file, style="Main.TFrame")
        self.debug_header = ttk.Label(self.debug_panel, text="调试日志", font=("Segoe UI", 10, "bold"), foreground=self.COLOR_TEXT, background=self.COLOR_BG_MAIN)
        self.debug_header.pack(anchor=W, pady=(0, 5))
        
        self.log_area = ScrolledText(self.debug_panel, height=8, state='disabled', font=self.FONT_MONO, bootstyle="round")
        self.log_area.pack(fill=BOTH, expand=YES)
        self.debug_panel.pack(fill=BOTH, expand=YES)
        self.debug_panel.pack_forget()

    def _create_radio_card(self, parent, text, value):
        """Creates a spaced radio button"""
        rb = ttk.Radiobutton(
            parent, 
            text=text, 
            variable=self.output_format, 
            value=value,
            bootstyle="primary"
        )
        rb.pack(side=LEFT, padx=(0, 20))

    def update_status(self, status_type, message):
        """
        Updates the status label and progress bar style.
        status_type: 'idle', 'processing', 'success', 'failed'
        """
        self.status_label.configure(text=message)
        
        if status_type == 'idle':
            self.status_label.configure(foreground="#666666")
            self.progress.configure(bootstyle="success", value=0, mode=INDETERMINATE)
            self.progress.stop()
            
        elif status_type == 'processing':
            self.status_label.configure(foreground=self.COLOR_PRIMARY)
            self.progress.configure(bootstyle="info-striped", mode=INDETERMINATE)
            self.progress.start(10)
            
        elif status_type == 'success':
            self.status_label.configure(foreground=self.COLOR_SUCCESS)
            self.progress.stop()
            self.progress.configure(bootstyle="success", mode=DETERMINATE, value=100)
            
        elif status_type == 'failed':
            self.status_label.configure(foreground=self.COLOR_DANGER)
            self.progress.stop()
            self.progress.configure(bootstyle="danger", mode=DETERMINATE, value=100)

    # --- Logic & Event Handlers ---

    def _browse_file(self):
        filetypes = [
            ("All Supported", "*.pdf;*.jpg;*.jpeg;*.png;*.bmp"),
            ("PDF Documents", "*.pdf"),
            ("Images", "*.jpg;*.jpeg;*.png;*.bmp")
        ]
        path = filedialog.askopenfilename(title="Select Input File", filetypes=filetypes)
        if path:
            self.input_path.set(path)
            if not self.output_dir.get():
                self.output_dir.set(str(Path(path).parent))

    def _browse_files(self):
        filetypes = [
            ("All Supported", "*.pdf;*.jpg;*.jpeg;*.png;*.bmp"),
            ("PDF Documents", "*.pdf"),
            ("Images", "*.jpg;*.jpeg;*.png;*.bmp")
        ]
        paths = filedialog.askopenfilenames(title="Select Input Files", filetypes=filetypes)
        if paths:
            self._add_files(list(paths))

    def _browse_output_dir(self):
        path = filedialog.askdirectory(title="Select Output Folder")
        if path:
            self.custom_output_dir.set(path)
            self.custom_output_enabled.set(True)

    def _save_config(self, parent_win=None):
        url = self.api_url.get().strip()
        token = self.api_token.get().strip()
        model = self.model_name.get().strip()
        custom_output_enabled = self.custom_output_enabled.get()
        custom_output_dir = self.custom_output_dir.get().strip()
        
        if not url or not token:
            Messagebox.show_warning("Incomplete Config", "Please enter both API URL and Token.", parent=parent_win)
            return

        self.config.api_url = url
        self.config.api_token = token
        self.config.model_name = model
        self.config.custom_output_enabled = custom_output_enabled
        self.config.custom_output_dir = custom_output_dir
        self.config.save_config()
        
        # Check for pending tasks and prompt
        has_pending = self.tasks and any(t['status'] == 'pending' for t in self.tasks.values())
        if has_pending:
            ans = Messagebox.yesno(
                "Configuration saved.\n\nDo you want to start processing the pending files now?", 
                "Start Processing", 
                parent=parent_win
            )
            if ans == 'Yes':
                if parent_win:
                    parent_win.destroy()
                self._start_conversion()
                return

        Messagebox.show_info("Saved", "Configuration has been successfully saved.", parent=parent_win)

    def _log(self, message):
        self.msg_queue.put(("log", message))
        # Infer status update from log message if needed, or rely on explicit status calls
        # For simple integration, we might want to update status text with log message if processing
        if "Status:" in message:
             # Extract status part for display
             self.msg_queue.put(("status_update", ("processing", message)))

    def _start_queue_listener(self):
        try:
            while True:
                task = self.msg_queue.get_nowait()
                action, data = task
                if action == "log":
                    self._append_log(data)
                elif action == "status_update":
                    stype, smsg = data
                    self.update_status(stype, smsg)
                elif action == "task_update":
                    task_id, status, progress = data
                    self._update_task_row(task_id, status, progress)
                elif action == "task_finish":
                    task_id, success, message, output_dir = data
                    self._finish_task(task_id, success, message, output_dir)
                elif action == "batch_finish":
                    summary = data
                    self._finish_batch(summary)
                elif action == "finish":
                    success, msg = data
                    self._on_conversion_finished(success, msg)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._start_queue_listener)

    def _append_log(self, message):
        self.log_area.text.configure(state='normal')
        self.log_area.insert(END, f"> {message}\n")
        self.log_area.see(END)
        self.log_area.text.configure(state='disabled')

    def _start_conversion(self):
        api_url = self.api_url.get().strip()
        api_token = self.api_token.get().strip()
        model_name = self.model_name.get().strip()
        
        missing_fields = []
        if not api_url: missing_fields.append("API URL")
        if not api_token: missing_fields.append("Access Token")
        if not self.tasks: missing_fields.append("Input Files")
        
        if missing_fields:
            Messagebox.show_error("Missing Information", f"Please fill in:\n\n• " + "\n• ".join(missing_fields))
            return
        
        self.convert_btn.configure(state='disabled', text="处理中...")
        self.update_status('processing', "Status: Processing...")
        
        self.log_area.text.configure(state='normal')
        self.log_area.delete('1.0', END)
        self.log_area.text.configure(state='disabled')
        
        self.engine.set_runtime_config(api_url, api_token, model_name)
        # Callback is already set in __init__, but ensuring runtime config is key
        
        target_format = self.output_format.get()
        threading.Thread(
            target=self._run_batch, 
            args=(target_format,), 
            daemon=True
        ).start()

    def _run_batch(self, fmt):
        try:
            total = len(self.tasks)
            success_count = 0
            failures = []
            self.msg_queue.put(("status_update", ("processing", "Status: Running batch...")))
            
            for task_id, info in list(self.tasks.items()):
                input_file = info["path"]
                if not os.path.exists(input_file):
                    failures.append(f"{os.path.basename(input_file)}: File not found")
                    self.msg_queue.put(("task_finish", (task_id, False, "File not found", None)))
                    continue
                
                output_dir = self._resolve_output_dir(input_file)
                if not output_dir:
                    failures.append(f"{os.path.basename(input_file)}: Invalid output folder")
                    self.msg_queue.put(("task_finish", (task_id, False, "Invalid output folder", None)))
                    continue
                
                try:
                    self.msg_queue.put(("task_update", (task_id, "⏳ 处理中", "0%")))
                    
                    # Define progress callback for this task
                    def progress_cb(percent):
                        self.msg_queue.put(("task_update", (task_id, "⏳ 处理中", f"{percent}%")))
                    
                    self.engine.run(input_file, output_dir, fmt, progress_callback=progress_cb)
                    
                    self.msg_queue.put(("task_update", (task_id, "✅ 已完成", "100%")))
                    self.msg_queue.put(("task_finish", (task_id, True, "Success", output_dir)))
                    success_count += 1
                except Exception as e:
                    self.msg_queue.put(("task_finish", (task_id, False, str(e), output_dir)))
                    failures.append(f"{os.path.basename(input_file)}: {e}")
            
            self.msg_queue.put(("batch_finish", {"total": total, "success": success_count, "failures": failures}))
        except Exception as e:
            self.msg_queue.put(("batch_finish", {"total": 0, "success": 0, "failures": [str(e)]}))

    def _on_conversion_finished(self, success, msg):
        self.convert_btn.configure(state='normal')
        
        if success:
            self.update_status('success', "Status: Conversion Successful!")
            self._append_log("--- Done ---")
            Messagebox.show_info("Success", msg)
        else:
            self.update_status('failed', "Status: Conversion Failed. See log for details.")
            self._append_log(f"!!! Error: {msg}")
            Messagebox.show_error("Error", msg)

    def _open_settings(self):
        win = ttk.Toplevel(self.root)
        win.title("设置")
        win.geometry("520x380")
        win.transient(self.root)
        win.grab_set()
        
        container = ttk.Frame(win, style="Main.TFrame")
        container.pack(fill=BOTH, expand=YES, padx=20, pady=20)
        
        ttk.Label(container, text="连接设置", style="Header.TLabel").pack(anchor=W, pady=(0, 10))
        
        row1 = ttk.Frame(container, style="Main.TFrame")
        row1.pack(fill=X, pady=6)
        ttk.Label(row1, text="API URL", style="Normal.TLabel", background=self.COLOR_BG_MAIN).pack(anchor=W, pady=(0, 2))
        ttk.Entry(row1, textvariable=self.api_url).pack(fill=X)
        
        row2 = ttk.Frame(container, style="Main.TFrame")
        row2.pack(fill=X, pady=6)
        ttk.Label(row2, text="Access Token", style="Normal.TLabel", background=self.COLOR_BG_MAIN).pack(anchor=W, pady=(0, 2))
        ttk.Entry(row2, textvariable=self.api_token, show="•").pack(fill=X)
        
        advanced_var = ttk.BooleanVar(value=False)
        advanced_frame = ttk.Frame(container, style="Main.TFrame")
        advanced_frame.pack(fill=X, pady=(10, 0))
        
        def toggle_advanced():
            if advanced_var.get():
                model_row.pack(fill=X, pady=6)
            else:
                model_row.pack_forget()
        
        ttk.Checkbutton(advanced_frame, text="高级设置", variable=advanced_var, command=toggle_advanced, bootstyle="secondary").pack(anchor=W)
        
        model_row = ttk.Frame(container, style="Main.TFrame")
        ttk.Label(model_row, text="Model Name", style="Normal.TLabel", background=self.COLOR_BG_MAIN).pack(anchor=W, pady=(0, 2))
        ttk.Entry(model_row, textvariable=self.model_name).pack(fill=X)
        
        output_section = ttk.Frame(container, style="Main.TFrame")
        output_section.pack(fill=X, pady=(16, 0))
        ttk.Label(output_section, text="输出设置", style="Header.TLabel").pack(anchor=W, pady=(0, 8))
        ttk.Checkbutton(output_section, text="使用自定义输出目录", variable=self.custom_output_enabled, bootstyle="secondary").pack(anchor=W)
        
        out_row = ttk.Frame(output_section, style="Main.TFrame")
        out_row.pack(fill=X, pady=6)
        ttk.Entry(out_row, textvariable=self.custom_output_dir).pack(side=LEFT, fill=X, expand=YES, padx=(0, 8))
        ttk.Button(out_row, text="选择", command=self._browse_output_dir, bootstyle="primary-outline").pack(side=LEFT)
        
        btn_row = ttk.Frame(container, style="Main.TFrame")
        btn_row.pack(fill=X, pady=(20, 0))
        ttk.Button(btn_row, text="保存", command=lambda: self._save_config(win), bootstyle="success").pack(side=RIGHT)
        ttk.Button(btn_row, text="关闭", command=win.destroy, bootstyle="secondary-outline").pack(side=RIGHT, padx=(0, 8))

    def _toggle_debug_panel(self):
        if self.debug_mode.get():
            self.debug_panel.pack(fill=BOTH, expand=YES)
        else:
            self.debug_panel.pack_forget()

    def _setup_drag_and_drop(self):
        try:
            self.root.tk.call('package', 'require', 'tkdnd')
            self.root.tk.call('tkdnd::drop_target', 'register', self.drop_area._w, '*')
            self.drop_area.bind('<<Drop>>', self._on_drop)
        except Exception:
            pass

    def _on_drop(self, event):
        data = event.data
        try:
            paths = self.root.tk.splitlist(data)
            self._add_files(list(paths))
        except Exception:
            pass

    def _add_files(self, paths):
        added_any = False
        for path in paths:
            if not path:
                continue
            file_path = path.strip()
            if file_path.startswith('{') and file_path.endswith('}'):
                file_path = file_path[1:-1]
            if not os.path.exists(file_path):
                continue
            if any(info["path"] == file_path for info in self.tasks.values()):
                continue
            file_name = os.path.basename(file_path)
            item_id = self.task_tree.insert("", END, values=(file_name, "待处理", "0%", "打开文件"))
            self.tasks[item_id] = {"path": file_path, "status": "pending", "output_dir": None}
            added_any = True
            
        if added_any:
            # Reset button state to allow starting new conversion
            self.convert_btn.configure(state='normal', text="开始", command=self._start_conversion)

    def _remove_selected(self):
        for item in self.task_tree.selection():
            if item in self.tasks:
                del self.tasks[item]
            self.task_tree.delete(item)

    def _clear_tasks(self):
        for item in list(self.tasks.keys()):
            self.task_tree.delete(item)
        self.tasks.clear()
        # Reset button state
        self.convert_btn.configure(state='normal', text="开始", command=self._start_conversion)
        self.update_status('idle', "Ready")
        self._log("Task list cleared.")

    def _on_task_double_click(self, event):
        item = self.task_tree.identify_row(event.y)
        if not item:
            return
        col = self.task_tree.identify_column(event.x)
        if col != "#4":
            return
        info = self.tasks.get(item)
        if not info:
            return
        output_dir = info.get("output_dir")
        if output_dir and os.path.exists(output_dir):
            os.startfile(output_dir)
        else:
            os.startfile(info["path"])

    def _resolve_output_dir(self, input_file):
        if self.custom_output_enabled.get() and self.custom_output_dir.get().strip():
            output_dir = self.custom_output_dir.get().strip()
        else:
            output_dir = f"{str(Path(input_file).parent)}_ocr"
        try:
            os.makedirs(output_dir, exist_ok=True)
            return output_dir
        except Exception:
            return None

    def _update_task_row(self, task_id, status, progress):
        if task_id not in self.tasks:
            return
        file_name = os.path.basename(self.tasks[task_id]["path"])
        action_text = "打开文件" if status.startswith("⏳") else "打开结果"
        self.task_tree.item(task_id, values=(file_name, status, progress, action_text))

    def _finish_task(self, task_id, success, message, output_dir):
        if task_id not in self.tasks:
            return
        status = "✅ 已完成" if success else "⚠️ 失败"
        progress = "100%" if success else "0%"
        self.tasks[task_id]["status"] = "done" if success else "failed"
        self.tasks[task_id]["output_dir"] = output_dir
        self._update_task_row(task_id, status, progress)
        if not success:
            self._append_log(f"!!! {os.path.basename(self.tasks[task_id]['path'])}: {message}")
        if success and output_dir:
            self.last_output_dir = output_dir

    def _finish_batch(self, summary):
        total = summary.get("total", 0)
        success = summary.get("success", 0)
        failures = summary.get("failures", [])
        if success > 0:
            self.update_status('success', f"Status: Completed {success}/{total}")
            self.convert_btn.configure(state='normal', text="打开输出文件夹", command=self._open_output_folder)
        else:
            self.update_status('failed', "Status: Conversion Failed. See log for details.")
            self.convert_btn.configure(state='normal', text="全部开始转换", command=self._start_conversion)
        if failures:
            for item in failures:
                self._append_log(f"!!! {item}")

    def _open_output_folder(self):
        if self.last_output_dir and os.path.exists(self.last_output_dir):
            os.startfile(self.last_output_dir)
        self.convert_btn.configure(text="全部开始转换", command=self._start_conversion)
