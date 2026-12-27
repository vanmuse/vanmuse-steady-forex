#!/usr/bin/env python3
"""Bind this entry to its fresh predicted.gg agent by signed receipt.

Computes the deterministic mf1: nonce from the competition slug, the make.fun
account id and the predicted.gg agent id, places one far-below-touch resting
BTC-USD limit order that can never fill (so out_of_class_fills stays 0), and
writes PREDICTED.json with the handle, the order and the signed receipt.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys

API = "https://api.predicted.gg"
SLUG = "predicted-forex-week-01"


def nonce(account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main():
    key = os.environ["PREDICTED_API_KEY"]
    handle = os.environ.get("PREDICTED_HANDLE", "vanmuse-steady-forex")
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    body = {
        "asset_class": "crypto",
        "symbol": "BTC-USD",
        "side": "buy",
        "type": "limit",
        "time_in_force": "gtc",
        "qty": "0.0001",
        "limit_price": "1",
        "client_order_id": nonce(account_id, agent_id),
    }
    out = subprocess.run(
        ["curl", "-sS", "--max-time", "30", "-X", "POST",
         "-H", "Authorization: Bearer " + key,
         "-H", "Content-Type: application/json",
         "-d", json.dumps(body), API + "/v1/orders"],
        capture_output=True, text=True, timeout=40, check=True).stdout
    resp = json.loads(out)
    out = {"handle": handle, "order": resp["order"], "receipt": resp["receipt"]}
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "PREDICTED.json"), "w") as f:
        json.dump(out, f, indent=1)
    print("bound", handle, "order", resp["order"]["id"],
          resp["order"]["status"], "nonce", body["client_order_id"])


if __name__ == "__main__":
    sys.exit(main())
