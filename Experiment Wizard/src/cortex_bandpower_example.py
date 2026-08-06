"""
cortex_bandpower_example.py

Minimal example that uses cortex.CortexClient to:
1) requestAccess
2) authorize
3) queryHeadsets
4) connectHeadset
5) createSession
6) subscribe to 'pow' stream
7) print incoming pow messages

Fill CLIENT_ID and CLIENT_SECRET before running.
"""

import time
import json
import sys

from cortex import CortexClient

# Replace these with your app's values
CLIENT_ID = 'Jtb5jmk4QG1QLjDix4d13xpv2EgX0urzc6pl9Ato'
CLIENT_SECRET = '8GPyQ7ePMEKJPRGpLNuBTHcSyp8rZ1FOHOBMCXrcAhzfnzAKYr1nXD3bRMMa2OfWgABZNW1pFq5w1MSckORLQQtD5gHZC3H5QDy9nG9dkrpvigS1Nf2TiXsuCwsn3574'
LICENSE_ID = ""  # optional

def main():
    client = CortexClient(ssl_verify=False, ca_certs=None)
    client.open()

    client.on("open", lambda: print("[cortex_example] WS open"))
    client.on("error", lambda e: print("[cortex_example] WS error:", e))
    client.on("close", lambda code, msg: print("[cortex_example] WS closed:", code, msg))

    def on_pow(payload):
        try:
            print("[POW]", json.dumps(payload))
        except Exception:
            print("[POW] (raw)", payload)

    client.on("pow", on_pow)

    # give the socket a moment
    time.sleep(0.2)

    try:
        print("[cortex_example] Requesting access...")
        resp = client.request_access(CLIENT_ID, CLIENT_SECRET, timeout=8.0)
        print("[requestAccess] =>", resp)

        print("[cortex_example] Authorizing...")
        resp = client.authorize(CLIENT_ID, CLIENT_SECRET, license_id=LICENSE_ID, debit=1, timeout=8.0)
        print("[authorize] =>", resp)
        if not isinstance(resp, dict) or "result" not in resp:
            print("Authorize failed or returned no result:", resp, file=sys.stderr)
            return
        cortex_token = resp["result"].get("cortexToken")
        if not cortex_token:
            print("No cortexToken in authorize response:", resp, file=sys.stderr)
            return

        print("[cortex_example] Querying headsets...")
        resp = client.query_headsets(timeout=5.0)
        print("[queryHeadsets] =>", resp)
        if not isinstance(resp, dict) or "result" not in resp or len(resp["result"]) == 0:
            print("No headsets found; connect headset with Emotiv Launcher and try again.")
            return
        headset_id = resp["result"][0]["id"]
        print("[cortex_example] Using headset:", headset_id)

        # try connectHeadset (may be optional)
        try:
            resp = client.connect_headset(headset_id, timeout=4.0)
            print("[connectHeadset] =>", resp)
        except Exception as e:
            print("[connectHeadset] warning:", e)

        print("[cortex_example] Creating session...")
        resp = client.create_session(cortex_token, headset_id, status="open", timeout=5.0)
        print("[createSession] =>", resp)
        if not isinstance(resp, dict) or "result" not in resp:
            print("Failed to create session:", resp)
            return
        session_id = resp["result"]["id"]

        print("[cortex_example] Subscribing to pow...")
        resp = client.subscribe(cortex_token, session_id, ["pow"], timeout=5.0)
        print("[subscribe] =>", resp)

        print("[cortex_example] Now receiving pow stream. Press Ctrl+C to stop.")
        while True:
            time.sleep(0.5)

    except KeyboardInterrupt:
        print("\n[cortex_example] KeyboardInterrupt, shutting down.")
    except TimeoutError as te:
        print("[cortex_example] Timeout:", te)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        client.close()
        print("[cortex_example] client closed.")


if __name__ == "__main__":
    main()