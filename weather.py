import os
import sys
import requests

# Replace with your actual API key
API_KEY = os.getenv("OWM_API_KEY") or "7f1d40bc1665ec04911b3997c4e68c3d"
BASE_URL = "https://api.openweathermap.org/data/2.5/weather"


def get_weather(city_query: str):
    params = {
        "q": city_query,            # e.g., "Colombo,LK"
        "appid": API_KEY,
        "units": "metric",
    }
    try:
        r = requests.get(BASE_URL, params=params, timeout=10)
    except requests.RequestException as e:
        print(f"❌ Network error: {e}")
        return

    if r.status_code == 200:
        data = r.json()
        main = data.get("main", {})
        weather = (data.get("weather") or [{}])[0]
        print(
            f"🌍 City: {data.get('name')}, {data.get('sys', {}).get('country', '')}")
        print(f"🌡️ Temperature: {main.get('temp', '?')}°C")
        print(f"💧 Humidity: {main.get('humidity', '?')}%")
        print(f"☁️ Weather: {weather.get('description', '').title()}")
    else:
        # Show the API’s message to understand the failure
        try:
            msg = r.json().get("message", "")
        except Exception:
            msg = r.text
        print(f"❌ API error {r.status_code}: {msg}")


if __name__ == "__main__":
    # Allow: python weather.py Colombo,LK
    if len(sys.argv) > 1:
        city = " ".join(sys.argv[1:])
    else:
        city = input("Enter city name (e.g., Colombo,LK): ").strip()

    if not API_KEY or API_KEY == "PUT_YOUR_KEY_HERE":
        print("❌ Missing API key. Set OWM_API_KEY env var or put the key in the file.")
        sys.exit(1)

    get_weather(city)
