import requests
import base64
import io
from PIL import Image
import sys

# Suppress SSL warnings
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def get_dummy_image_b64():
    img = Image.new('RGB', (100, 100), color='white')
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')

# HTTP instead of HTTPS
API_URL = "http://df2dt7zevdv631k3.aistudio-app.com/layout-parsing"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"

def test_sync_http():
    print(f"Testing Sync URL (HTTP): {API_URL}", flush=True)
    
    b64 = get_dummy_image_b64()
    
    # Try 1: Token in URL, Image in JSON
    url = f"{API_URL}?access_token={TOKEN}"
    data = {'image': b64}
    try:
        print("--- Attempt 1: Token in URL, Image in JSON (HTTP) ---", flush=True)
        r = requests.post(url, json=data, timeout=10)
        print(f"Status: {r.status_code}", flush=True)
        print(f"Response: {r.text[:200]}", flush=True)
    except Exception as e:
        print(f"Error: {e}", flush=True)

if __name__ == "__main__":
    test_sync_http()
