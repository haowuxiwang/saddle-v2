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

def test_models():
    print("\n--- Testing Model Name Variations ---")
    url = f"{JOB_URL}?access_token={TOKEN}"
    b64 = get_dummy_image_b64()
    
    models = [
        "PaddleOCR-VL-1.5", # User provided
        "paddleocr-vl-1.5",
        "PaddleOCR_VL_1.5",
        "PaddleOCR-v1.5",
        "v1.5",
        "latest",
        "server_default",
        ""
    ]
    
    for m in models:
        data = {
            'image': b64,
            'model': m
        }
        try:
            r = requests.post(url, data=data)
            print(f"Model '{m}': {r.status_code}")
        except: pass

if __name__ == "__main__":
    test_models()
