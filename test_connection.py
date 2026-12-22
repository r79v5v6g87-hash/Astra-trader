
import json
import urllib.request

BASE_URL = "https://api-sim.weex.com"

ENDPOINTS = [
    "/capi/v3/market/time",
    "/capi/v3/market/exchangeInfo",
    "/capi/v3/market/ticker/24hr"
]


def test_connection():
    print("ASTRA TRADER AI")
    print("WEEX SIMULATION CONNECTION TEST")
    print("-" * 40)

    for endpoint in ENDPOINTS:
        url = BASE_URL + endpoint

        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Astra-Trader-AI/0.1"}
            )

            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode())

                print("\nSUCCESS:", endpoint)
                print("HTTP:", response.status)

                if isinstance(data, list):
                    print("Records:", len(data))
                elif isinstance(data, dict):
                    print("Response keys:", list(data.keys())[:10])

        except Exception as error:
            print("\nFAILED:", endpoint)
            print("Reason:", error)

    print("\nConnection test finished.")


if __name__ == "__main__":
    test_connection()
