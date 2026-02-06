import requests
import base64
import io
from PIL import Image

def get_dummy_image_b64():
    img = Image.new('RGB', (100, 100), color='white')
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
TOKEN = "26f37846752b6d93003fd17cdb6182a9fda4ab94"
MODEL = "PaddleOCR-VL-1.5"

def test_no_headers():
    print("\n--- Testing No Manual Headers ---")
    url = f"{JOB_URL}?access_token={TOKEN}"
    b64 = get_dummy_image_b64()
    
    data = {
        'image': b64,
        'model': MODEL
    }
    try:
        r = requests.post(url, data=data) # requests adds header automatically
        print(f"Status: {r.status_code}")
        print(f"Response: {r.text}")
    except Exception as e: print(e)

def test_param_names():
    print("\n--- Testing Param Names ---")
    url = f"{JOB_URL}?access_token={TOKEN}"
    b64 = get_dummy_image_b64()
    
    # Try 'img'
    try:
        r = requests.post(url, data={'img': b64, 'model': MODEL})
        print(f"img: {r.status_code}")
    except: pass
    
    # Try 'image_base64'
    try:
        r = requests.post(url, data={'image_base64': b64, 'model': MODEL})
        print(f"image_base64: {r.status_code}")
    except: pass

def check_models_endpoint():
    print("\n--- Checking Models Endpoint ---")
    base = "https://paddleocr.aistudio-app.com/api/v2/ocr"
    eps = ["/models", "/info", "/version"]
    
    for ep in eps:
        url = base + ep
        try:
            r = requests.get(url, timeout=3)
            print(f"GET {ep}: {r.status_code}")
        except: pass

if __name__ == "__main__":
    test_no_headers()
    test_param_names()
    check_models_endpoint()
