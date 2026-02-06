import unittest
from unittest.mock import MagicMock, patch
import tkinter as tk
import ttkbootstrap as ttk
from ui.main_window import AppUI
import os
from types import SimpleNamespace

class TestAppUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create a root window for StringVar to work, but hide it
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.mock_config = MagicMock()
        self.mock_config.api_url = "http://test-api"
        self.mock_config.api_token = "test-token"
        self.mock_config.model_name = "PaddleOCR-VL-1.5"
        self.mock_config.custom_output_enabled = False
        self.mock_config.custom_output_dir = ""
        
        self.mock_engine = MagicMock()
        
        # Patch UI interactions
        self.root.after = MagicMock()
        
        self.patcher_mb = patch('ui.main_window.Messagebox')
        self.mock_mb = self.patcher_mb.start()
        
        self.patcher_fd = patch('ui.main_window.filedialog')
        self.mock_fd = self.patcher_fd.start()

        self.patcher_thread = patch('ui.main_window.threading.Thread')
        self.mock_thread = self.patcher_thread.start()
        
        self.patcher_path = patch('ui.main_window.os.path.exists')
        self.mock_path_exists = self.patcher_path.start()
        self.mock_path_exists.return_value = True
        
        self.patcher_makedirs = patch('ui.main_window.os.makedirs')
        self.mock_makedirs = self.patcher_makedirs.start()

        self.app = AppUI(self.root, self.mock_config, self.mock_engine)

    def tearDown(self):
        self.patcher_mb.stop()
        self.patcher_fd.stop()
        self.patcher_thread.stop()
        self.patcher_path.stop()
        self.patcher_makedirs.stop()
        for child in list(self.root.winfo_children()):
            try:
                child.destroy()
            except Exception:
                pass

    def _find_widgets(self, parent, widget_type=None, text=None):
        matches = []
        for child in parent.winfo_children():
            ok_type = widget_type is None or isinstance(child, widget_type)
            ok_text = True
            if text is not None:
                try:
                    ok_text = child.cget("text") == text
                except Exception:
                    ok_text = False
            if ok_type and ok_text:
                matches.append(child)
            matches.extend(self._find_widgets(child, widget_type, text))
        return matches

    def test_initial_state(self):
        self.assertEqual(self.app.api_url.get(), "http://test-api")
        self.assertEqual(self.app.api_token.get(), "test-token")
        self.assertEqual(self.app.output_format.get(), "Word")

    def test_browse_file(self):
        self.mock_fd.askopenfilename.return_value = "/path/to/test.jpg"
        self.app._browse_file()
        self.assertEqual(self.app.input_path.get(), "/path/to/test.jpg")
        # Should auto-set output dir
        self.assertTrue(self.app.output_dir.get().endswith("to"))

    def test_browse_output_dir(self):
        self.mock_fd.askdirectory.return_value = "/path/to/output"
        self.app._browse_output_dir()
        self.assertEqual(self.app.custom_output_dir.get(), "/path/to/output")
        self.assertTrue(self.app.custom_output_enabled.get())

    def test_browse_folder(self):
        with patch.object(self.app, '_add_files') as mock_add:
            self.mock_fd.askdirectory.return_value = "/path/to/folder"
            self.app._browse_folder()
            mock_add.assert_called_with(["/path/to/folder"])

    def test_expand_input_paths_with_file(self):
        with patch('ui.main_window.os.path.isdir', return_value=False):
            result = self.app._expand_input_paths(["/path/to/test.png"])
        self.assertEqual(result, ["/path/to/test.png"])

    def test_expand_input_paths_with_folder(self):
        with patch('ui.main_window.os.path.isdir', return_value=True), \
             patch('ui.main_window.os.walk') as mock_walk:
            mock_walk.return_value = [
                ("/path/to/folder", [], ["a.jpg", "b.txt", "c.png"])
            ]
            result = self.app._expand_input_paths(["/path/to/folder"])
        self.assertEqual(result, [os.path.join("/path/to/folder", "a.jpg"), os.path.join("/path/to/folder", "c.png")])

    def test_add_files_no_supported(self):
        with patch.object(self.app, '_expand_input_paths', return_value=[]), \
             patch.object(self.app, '_log') as mock_log:
            self.app._add_files(["/path/to/unknown.xyz"])
            mock_log.assert_called()

    def test_save_config_invalid(self):
        self.app.api_url.set("")
        self.app._save_config()
        self.mock_mb.show_warning.assert_called()
        self.mock_config.save_config.assert_not_called()

    def test_save_config_valid(self):
        self.app.api_url.set("http://new-url")
        self.app.api_token.set("new-token")
        self.app._save_config()
        self.assertEqual(self.mock_config.api_url, "http://new-url")
        self.mock_config.save_config.assert_called()
        self.mock_mb.show_info.assert_called()

    def test_start_conversion_validation_fail(self):
        self.app._start_conversion()
        self.mock_mb.show_error.assert_called() # It uses show_error for missing info
        self.mock_thread.assert_not_called()

    def test_start_conversion_success(self):
        self.app.tasks["task-1"] = {"path": "/path/to/test.jpg", "status": "pending", "output_dir": None}
        
        self.app._start_conversion()
        
        self.mock_thread.assert_called()
        call_args = self.mock_thread.call_args[1]
        self.assertEqual(call_args['target'], self.app._run_batch)
        self.assertEqual(call_args['args'][0], self.app.output_format.get())

    def test_conversion_finished_success(self):
        self.app._on_conversion_finished(True, "Done")
        self.mock_mb.show_info.assert_called_with("Success", "Done")
        self.assertEqual(str(self.app.convert_btn['state']), 'normal')

    def test_conversion_finished_failure(self):
        self.app._on_conversion_finished(False, "Failed")
        self.mock_mb.show_error.assert_called_with("Error", "Failed")
        self.assertEqual(str(self.app.convert_btn['state']), 'normal')

    def test_check_first_run_opens_settings(self):
        self.app.api_url.set("")
        self.app.api_token.set("")
        with patch.object(self.app, '_open_settings') as mock_open:
            self.app._check_first_run()
        self.mock_mb.show_info.assert_called()
        mock_open.assert_called()

    def test_browse_files_calls_add(self):
        self.mock_fd.askopenfilenames.return_value = ["/path/to/a.jpg", "/path/to/b.png"]
        with patch.object(self.app, '_add_files') as mock_add:
            self.app._browse_files()
            mock_add.assert_called_with(["/path/to/a.jpg", "/path/to/b.png"])

    def test_save_config_pending_yes(self):
        self.app.tasks["task-1"] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        self.app.api_url.set("http://new-url")
        self.app.api_token.set("new-token")
        self.mock_mb.yesno.return_value = "Yes"
        parent_win = MagicMock()
        with patch.object(self.app, '_start_conversion') as mock_start:
            self.app._save_config(parent_win)
        mock_start.assert_called()
        parent_win.destroy.assert_called()

    def test_start_queue_listener_processes(self):
        self.app.msg_queue.put(("log", "x"))
        self.app.msg_queue.put(("status_update", ("processing", "y")))
        self.app.msg_queue.put(("task_update", ("1", "done", "10%")))
        self.app.msg_queue.put(("task_finish", ("1", True, "ok", "/out")))
        self.app.msg_queue.put(("batch_finish", {"total": 1, "success": 1, "failures": []}))
        self.app.msg_queue.put(("finish", (True, "ok")))
        with patch.object(self.app, '_append_log') as mock_log, \
             patch.object(self.app, 'update_status') as mock_status, \
             patch.object(self.app, '_update_task_row') as mock_task, \
             patch.object(self.app, '_finish_task') as mock_finish, \
             patch.object(self.app, '_finish_batch') as mock_batch, \
             patch.object(self.app, '_on_conversion_finished') as mock_done:
            self.app._start_queue_listener()
        self.assertTrue(mock_log.called)
        self.assertTrue(mock_status.called)
        self.assertTrue(mock_task.called)
        self.assertTrue(mock_finish.called)
        self.assertTrue(mock_batch.called)
        self.assertTrue(mock_done.called)

    def test_run_batch_success_and_failure(self):
        self.app.tasks["task-1"] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        self.app.tasks["task-2"] = {"path": "/path/to/b.jpg", "status": "pending", "output_dir": None}
        def exists_side_effect(path):
            return path in ["/path/to/a.jpg", "/out/a", "/path/to/out"]
        self.mock_path_exists.side_effect = exists_side_effect
        with patch.object(self.app, '_resolve_output_dir', side_effect=["/out/a", None]), \
             patch.object(self.mock_engine, 'run') as mock_run:
            self.app._run_batch("Word")
        self.assertTrue(mock_run.called)

    def test_on_task_double_click(self):
        item_id = self.app.task_tree.insert("", "end", values=("a.jpg", "done", "100%", "打开结果"))
        self.app.tasks[item_id] = {"path": "/path/to/a.jpg", "status": "done", "output_dir": "/out"}
        self.app.task_tree.update_idletasks()
        event = SimpleNamespace(x=10, y=10)
        with patch.object(self.app.task_tree, "identify_row", return_value=item_id), \
             patch.object(self.app.task_tree, "identify_column", return_value="#4"), \
             patch('ui.main_window.os.startfile') as mock_start:
            self.app._on_task_double_click(event)
        mock_start.assert_called()

    def test_toggle_debug_panel(self):
        self.app.debug_mode.set(True)
        self.app._toggle_debug_panel()
        self.app.debug_panel.update_idletasks()
        self.assertNotEqual(self.app.debug_panel.winfo_manager(), "")
        self.app.debug_mode.set(False)
        self.app._toggle_debug_panel()
        self.assertEqual(self.app.debug_panel.winfo_manager(), "")

    def test_finish_batch_updates_ui(self):
        self.app._finish_batch({"total": 1, "success": 1, "failures": []})
        self.assertEqual(self.app.convert_btn.cget("text"), "打开输出文件夹")

    def test_open_output_folder(self):
        self.app.last_output_dir = "/path/to/out"
        with patch('ui.main_window.os.startfile') as mock_start:
            self.app._open_output_folder()
        mock_start.assert_called()

    def test_set_stage(self):
        self.app._set_stage("识别")
        self.assertEqual(str(self.app.stage_labels["识别"].cget("foreground")), "#0078D4")

    def test_should_reset_tasks_for_new_input(self):
        self.app.tasks["task-1"] = {"path": "/path/to/a.jpg", "status": "done", "output_dir": "/out"}
        self.app.input_path.set("/path/to/a.jpg")
        self.assertTrue(self.app._should_reset_tasks_for_new_input())
        self.app.input_path.set("/path/to/b.jpg")
        self.assertTrue(self.app._should_reset_tasks_for_new_input())

    def test_update_status_all_states(self):
        self.app.update_status("idle", "Idle")
        self.app.update_status("processing", "Processing")
        self.app.update_status("success", "Success")
        self.app.update_status("failed", "Failed")
        self.assertEqual(self.app.status_label.cget("text"), "Failed")

    def test_log_infers_status_update(self):
        self.app._log("Status: Working")
        with patch.object(self.app, 'update_status') as mock_status:
            self.app._start_queue_listener()
        self.assertTrue(mock_status.called)

    def test_run_batch_missing_file(self):
        self.app.tasks["task-1"] = {"path": "/path/to/missing.jpg", "status": "pending", "output_dir": None}
        self.mock_path_exists.return_value = False
        self.app._run_batch("Word")
        self.assertFalse(self.app.msg_queue.empty())

    def test_run_batch_engine_error(self):
        self.app.tasks["task-1"] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        self.mock_path_exists.return_value = True
        with patch.object(self.app, '_resolve_output_dir', return_value="/out"), \
             patch.object(self.mock_engine, 'run', side_effect=Exception("fail")):
            self.app._run_batch("Word")
        self.assertFalse(self.app.msg_queue.empty())

    def test_on_drop_parses_paths(self):
        event = SimpleNamespace(data="{file:///C:/path/to/a.jpg}")
        expected_path = os.path.normpath("C:/path/to/a.jpg")
        with patch.object(self.app, '_add_files') as mock_add:
            self.app._on_drop(event)
        mock_add.assert_called_once_with([expected_path])

    def test_collect_images_from_dir(self):
        with patch('ui.main_window.os.walk') as mock_walk:
            mock_walk.return_value = [
                ("/path/to/folder", [], ["a.jpg", "b.txt", "c.png"])
            ]
            result = self.app._collect_images_from_dir("/path/to/folder")
        self.assertEqual(result, [os.path.join("/path/to/folder", "a.jpg"), os.path.join("/path/to/folder", "c.png")])

    def test_is_supported_file(self):
        self.assertTrue(self.app._is_supported_file("/path/to/a.jpg"))
        self.assertFalse(self.app._is_supported_file("/path/to/a.txt"))

    def test_remove_selected(self):
        item_id = self.app.task_tree.insert("", "end", values=("a.jpg", "pending", "0%", "打开文件"))
        self.app.tasks[item_id] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        self.app.task_tree.selection_set(item_id)
        self.app._remove_selected()
        self.assertNotIn(item_id, self.app.tasks)

    def test_clear_tasks_no_log(self):
        item_id = self.app.task_tree.insert("", "end", values=("a.jpg", "pending", "0%", "打开文件"))
        self.app.tasks[item_id] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        with patch.object(self.app, '_log') as mock_log:
            self.app._clear_tasks(log_message=False)
        mock_log.assert_not_called()

    def test_update_task_row(self):
        item_id = self.app.task_tree.insert("", "end", values=("a.jpg", "pending", "0%", "打开文件"))
        self.app.tasks[item_id] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        self.app._update_task_row(item_id, "⏳ 处理中", "10%")
        values = self.app.task_tree.item(item_id)["values"]
        self.assertEqual(values[1], "⏳ 处理中")

    def test_finish_task_failure_logs(self):
        item_id = self.app.task_tree.insert("", "end", values=("a.jpg", "pending", "0%", "打开文件"))
        self.app.tasks[item_id] = {"path": "/path/to/a.jpg", "status": "pending", "output_dir": None}
        with patch.object(self.app, '_append_log') as mock_log:
            self.app._finish_task(item_id, False, "err", None)
        self.assertTrue(mock_log.called)

    def test_finish_batch_failure_path(self):
        summary = {"total": 1, "success": 0, "failures": ["bad"]}
        self.app._finish_batch(summary)
        self.assertEqual(self.app.convert_btn.cget("text"), "全部开始转换")

    def test_open_output_folder_no_dir(self):
        self.app.last_output_dir = "/path/to/out"
        self.mock_path_exists.return_value = False
        with patch('ui.main_window.os.startfile') as mock_start:
            self.app._open_output_folder()
        mock_start.assert_not_called()

    def test_set_stage_invalid(self):
        self.app._set_stage("invalid")
        self.assertIn("上传", self.app.stage_labels)

    def test_resolve_output_dir_custom_error(self):
        self.app.custom_output_enabled.set(True)
        self.app.custom_output_dir.set("/bad/out")
        self.mock_makedirs.side_effect = Exception("fail")
        result = self.app._resolve_output_dir("/path/to/a.jpg")
        self.assertIsNone(result)
        self.mock_makedirs.side_effect = None

    def test_open_settings_toggles(self):
        self.app._open_settings()
        tops = [w for w in self.root.winfo_children() if isinstance(w, ttk.Toplevel)]
        self.assertTrue(tops)
        win = tops[0]
        for cb in self._find_widgets(win, ttk.Checkbutton, "显示"):
            cb.invoke()
            cb.invoke()
        for cb in self._find_widgets(win, ttk.Checkbutton, "启用高级设置"):
            cb.invoke()
            cb.invoke()
        for cb in self._find_widgets(win, ttk.Checkbutton, "使用自定义输出目录"):
            cb.invoke()
            cb.invoke()
        win.destroy()

    def test_setup_drag_and_drop_noop(self):
        self.app._setup_drag_and_drop()

if __name__ == '__main__':
    unittest.main()
