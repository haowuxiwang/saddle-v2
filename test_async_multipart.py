import requests
import base64
import io
import json
import time
from PIL import Image
import urllib3
import sys

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

API_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def get_dummy_image_bytes():
    img = Image.new('RGB', (100, 100), color='white')
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return buf.getvalue()

def test_async_multipart():
    print(f"Testing Async URL (Multipart): {API_URL}", flush=True)
    img_bytes = get_dummy_image_bytes()

    headers = {
        'Authorization': f"token {TOKEN}"
    }
    
    # Variation 1: Multipart with 'file' and 'model'
    print("\n--- Variation 1: Multipart 'file' + 'model' ---", flush=True)
    files = {
        'file': ('test.jpg', img_bytes, 'image/jpeg')
    }
    data = {'model': MODEL}
    
    try:
        r = requests.post(API_URL, files=files, data=data, headers=headers, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

    # Variation 2: Multipart with 'image' and 'model'
    print("\n--- Variation 2: Multipart 'image' + 'model' ---", flush=True)
    files = {
        'image': ('test.jpg', img_bytes, 'image/jpeg')
    }
    data = {'model': MODEL}
    
    try:
        r = requests.post(API_URL, files=files, data=data, headers=headers, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

if __name__ == "__main__":
    test_async_multipart()
