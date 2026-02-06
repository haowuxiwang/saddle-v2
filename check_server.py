import requests

def check_health():
    base_url = "https://paddleocr.aistudio-app.com"
    endpoints = ["/", "/api", "/health", "/api/v2/ocr/jobs"]
    
    for ep in endpoints:
        url = base_url + ep
        try:
            r = requests.get(url, timeout=5)
            print(f"GET {url}: {r.status_code}")
        except Exception as e:
            print(f"GET {url}: Error {e}")

if __name__ == "__main__":
    check_health()
