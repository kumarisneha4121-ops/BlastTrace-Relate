import requests
import json

url = "http://127.0.0.1:8000/triage/0/feedback"

payload = {
  "correct_commit_id": "655eca5a",
  "incorrect_commit_ids": ["655eca5b"],
  "engineer_name": "Chinmay"
}

print(f"Sending feedback to {url}...")
response = requests.post(url, json=payload)

print(f"Status Code: {response.status_code}")
print("Response JSON:")
print(json.dumps(response.json(), indent=2))