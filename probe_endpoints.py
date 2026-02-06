import requests

BASE_URL = "https://paddleocr.aistudio-app.com"
PATHS = [
    "/layout-parsing",
    "/api/layout-parsing",
    "/api/v2/ocr/layout",
    "/api/v2/ocr/sync",
    "/api/v2/ocr/predict",
    "/api/v2/ocr/general",
    "/api/v2/layout",
    "/predict",
    "/ocr"
]

def probe():
    print(f"Probing {BASE_URL}...")
    for p in PATHS:
        url = BASE_URL + p
        try:
            # Try GET first
            r = requests.get(url, timeout=3)
            print(f"GET {p}: {r.status_code}")
        except Exception as e:
            pass
            
        try:
            # Try POST
            r = requests.post(url, timeout=3)
            print(f"POST {p}: {r.status_code}")
        except Exception as e:
            pass

if __name__ == "__main__":
    probe()
