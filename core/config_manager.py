import json
import os
import sys
import logging

logger = logging.getLogger(__name__)

def _default_config_path():
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "config.json")

class ConfigManager:
    def __init__(self, config_file=None):
        self.config_file = config_file or _default_config_path()
        self.config = {}
        self._load_config()

    def _load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    self.config = json.load(f)
            except Exception as e:
                logger.warning(f"Error loading config: {e}")
                self.config = {}
        else:
            self.config = {}

    def save_config(self):
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            logger.warning(f"Error saving config: {e}")

    def get(self, key, default=None):
        return self.config.get(key, default)

    def set(self, key, value):
        self.config[key] = value

    @property
    def api_url(self):
        # Default to Async OCR Endpoint
        return self.get("api_url", "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs")

    @api_url.setter
    def api_url(self, value):
        self.set("api_url", value)

    @property
    def api_token(self):
        return self.get("api_token", "")

    @api_token.setter
    def api_token(self, value):
        self.set("api_token", value)

    @property
    def model_name(self):
        return self.get("model_name", "PaddleOCR-VL-1.5")

    @model_name.setter
    def model_name(self, value):
        self.set("model_name", value)

    @property
    def custom_output_enabled(self):
        return bool(self.get("custom_output_enabled", False))

    @custom_output_enabled.setter
    def custom_output_enabled(self, value):
        self.set("custom_output_enabled", bool(value))

    @property
    def custom_output_dir(self):
        return self.get("custom_output_dir", "")

    @custom_output_dir.setter
    def custom_output_dir(self, value):
        self.set("custom_output_dir", value)
