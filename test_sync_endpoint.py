import requests
import base64
import io
import json
from PIL import Image
import urllib3
import sys

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

API_URL = "https://df2dt7zevdv631k3.aistudio-app.com/layout-parsing"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def get_dummy_image_b64():
    try:
        img = Image.new('RGB', (100, 100), color='white')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        return base64.b64encode(buf.getvalue()).decode('utf-8')
    except Exception as e:
        print(f"Error creating dummy image: {e}")
        return ""

def test_sync():
    print(f"Testing Sync URL: {API_URL}", flush=True)
    b64 = get_dummy_image_b64()
    if not b64: return

    # Variation 1: Token in URL (Original)
    print("\n--- Variation 1: Token in URL ---", flush=True)
    url = f"{API_URL}?access_token={TOKEN}"
    data = {'image': b64, 'model': MODEL}
    try:
        r = requests.post(url, json=data, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

    # Variation 2: Token in Header (Authorization)
    print("\n--- Variation 2: Token in Header (Authorization) ---", flush=True)
    headers = {'Authorization': f"token {TOKEN}", 'Content-Type': 'application/json'}
    try:
        r = requests.post(API_URL, json=data, headers=headers, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

    # Variation 3: Token in Header (x-aistudio-token - common in some Baidu apps)
    print("\n--- Variation 3: Token in Header (x-aistudio-token) ---", flush=True)
    headers = {'x-aistudio-token': TOKEN, 'Content-Type': 'application/json'}
    try:
        r = requests.post(API_URL, json=data, headers=headers, timeout=30, verify=False)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

if __name__ == "__main__":
    test_sync()
