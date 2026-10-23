import json

import requests

"""verilog, rtl data exploration"""

"""
from datasets import load_dataset
dataset = load_dataset("ESCAD/OpenRTLSet")
"""

url = "https://datasets-server.huggingface.co/rows"

params = {
    "dataset": "ESCAD/OpenRTLSet",
    "config": "default",
    "split": "train",
    "offset": 0,
    "length": 3,
}

response = requests.get(url, params=params, timeout=30)

# raise an exception if the req failed
response.raise_for_status()

data = response.json()

# top level keys
print("top-level keys:", data.keys())

# keys of the first result
print("result keys:", data["rows"][0].keys())

# rtl sample's fileds
print("dataset fields:", data["rows"][0]["row"].keys())

# pretty print one example
print(json.dumps(data["rows"][0], indent=2)[:3000])

print("Total rows:", data.get("num_rows_total"))

for item in data["rows"]:
    sample = item["row"]
    print("\n======= VERILOG =======")
    print(sample["full_code"])
    rtl = sample["full_code"]
    with open("baseline.v", "w") as f:
        f.write(rtl)
