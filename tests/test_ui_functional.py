import unittest
from unittest.mock import MagicMock, patch
import tkinter as tk
import ttkbootstrap as ttk
from ui.main_window import AppUI
import os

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

if __name__ == '__main__':
    unittest.main()
