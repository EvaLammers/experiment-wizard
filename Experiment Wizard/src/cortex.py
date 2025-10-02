# cortex.py
# Robust Cortex WebSocket client for Python 3.x
# Replace existing cortex.py with this complete implementation.

import json
import threading
import time
import ssl
from datetime import datetime

try:
    import websocket  # websocket-client
except Exception as e:
    raise RuntimeError("Missing dependency 'websocket-client'. Install with: pip install websocket-client") from e


class CortexClient:
    """
    A small Cortex WebSocket client:
      - open() starts a background thread for websocket.run_forever
      - send_and_wait(method, params) sends JSON-RPC and waits for response
      - on(event, callback) / emit(event, *args) minimal event system
    """

    def __init__(self, url="wss://localhost:6868", ssl_verify=False, ca_certs=None):
        self.url = url
        self.ssl_verify = ssl_verify
        self.ca_certs = ca_certs
        self.ws = None
        self._thread = None
        self._stop_evt = threading.Event()

        # simple event handlers dict: event_name -> [callables]
        self._handlers = {}

        # request/response sync
        self._next_id = 1
        self._lock = threading.Lock()
        self._resp_events = {}   # id -> threading.Event
        self._responses = {}     # id -> response dict

    # -------------
    # Event helpers
    # -------------
    def on(self, event_name, callback):
        """Register callback(event_data) for event_name."""
        self._handlers.setdefault(event_name, []).append(callback)

    def emit(self, event_name, *args, **kwargs):
        """Call registered handlers for event_name."""
        for cb in list(self._handlers.get(event_name, [])):
            try:
                cb(*args, **kwargs)
            except Exception:
                # Avoid crashing on handler exceptions
                import traceback
                traceback.print_exc()

    # ----------------------
    # Low-level websocket
    # ----------------------
    def open(self):
        """Open WebSocket connection and start background thread."""
        if self.ws is not None:
            return

        # Create WebSocketApp with bound callbacks
        self.ws = websocket.WebSocketApp(
            self.url,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close
        )

        # ssl options
        if self.ssl_verify:
            sslopt = {'cert_reqs': ssl.CERT_REQUIRED}
            if self.ca_certs:
                sslopt['ca_certs'] = self.ca_certs
        else:
            sslopt = {'cert_reqs': ssl.CERT_NONE}

        # Run in background thread
        thread_name = "CortexWS-" + datetime.now().strftime("%Y%m%d%H%M%S")
        self._thread = threading.Thread(
            target=self.ws.run_forever,
            kwargs={'sslopt': sslopt},
            name=thread_name,
            daemon=True
        )
        self._thread.start()

        # brief pause to allow connection handshake to start (non-blocking)
        time.sleep(0.15)

    def wait_until_open(self, timeout=5.0):
        """
        Block until the WebSocket connection is open or timeout expires.
        Returns True if open, False if not.
        """
        if not self.ws:
            return False

        start = time.time()
        while time.time() - start < timeout:
            if self.ws.sock and self.ws.sock.connected:
                return True
            time.sleep(0.05)
        return False

    def close(self, wait=True, timeout=2.0):
        """Close websocket and stop thread."""
        self._stop_evt.set()
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass
        if wait and self._thread and self._thread.is_alive():
            self._thread.join(timeout)

    def send_json(self, msg):
        """Send JSON (dict) over WS. If WS not ready, raises RuntimeError."""
        if not self.ws:
            raise RuntimeError("WebSocket is not open; call open() first.")
        raw = json.dumps(msg)
        self.ws.send(raw)

    # ----------------------
    # Request/response helpers
    # ----------------------
    def _next_msg_id(self):
        with self._lock:
            i = self._next_id
            self._next_id += 1
            return i

    def send_and_wait(self, method, params=None, timeout=5.0):
        """
        Send a JSON-RPC message (method + params) and wait for the response.
        Returns the parsed JSON response dict or raises TimeoutError.
        """
        if params is None:
            params = {}
        msg_id = self._next_msg_id()
        msg = {"id": msg_id, "jsonrpc": "2.0", "method": method, "params": params}

        ev = threading.Event()
        self._resp_events[msg_id] = ev

        # send (may raise)
        self.send_json(msg)

        finished = ev.wait(timeout)
        resp = self._responses.pop(msg_id, None)
        # cleanup event
        self._resp_events.pop(msg_id, None)

        if not finished:
            raise TimeoutError("Timeout waiting for response to id=%s method=%s" % (msg_id, method))
        return resp

    # ----------------------
    # High-level Cortex helpers
    # ----------------------
    def request_access(self, client_id, client_secret, timeout=10.0):
        params = {"clientId": client_id, "clientSecret": client_secret}
        return self.send_and_wait("requestAccess", params, timeout)

    def authorize(self, client_id, client_secret, license_id=None, debit=1, timeout=10.0):
        params = {"clientId": client_id, "clientSecret": client_secret, "debit": debit}
        if license_id:
            params["license"] = license_id
        return self.send_and_wait("authorize", params, timeout)

    def query_headsets(self, timeout=5.0):
        return self.send_and_wait("queryHeadsets", {}, timeout)

    def connect_headset(self, headset_id, timeout=5.0):
        return self.send_and_wait("connectHeadset", {"headset": headset_id}, timeout)

    def create_session(self, cortex_token, headset, status="open", timeout=5.0):
        params = {"cortexToken": cortex_token, "headset": headset, "status": status}
        return self.send_and_wait("createSession", params, timeout)

    def subscribe(self, cortex_token, session, streams, timeout=5.0):
        params = {"cortexToken": cortex_token, "session": session, "streams": streams}
        return self.send_and_wait("subscribe", params, timeout)

    # ----------------------
    # Internal websocket callbacks
    # ----------------------
    def _on_open(self, ws):
        self.emit("open")

    def _on_error(self, ws, err):
        self.emit("error", err)

    def _on_close(self, ws, close_status_code, close_msg):
        self.emit("close", close_status_code, close_msg)

    def _on_message(self, ws, raw_message):
        """
        Called whenever any message is received.

        Behavior:
        - If message has 'id' -> treat as response to a previous request: store response,
          set the waiting event, and also try to extract 'cols' information from the response
          (e.g. result.success[*]['cols'] or result['cols']) so subsequent pow list payloads
          can be mapped to channel names.
        - Otherwise treat as streaming data: emit 'stream' and also try to extract/normalize
          'pow' payloads. If a pow payload is a list and we already have column names,
          convert to dict(channel->value) before emitting 'pow'.
        """
        try:
            data = json.loads(raw_message)
        except Exception:
            # Non-JSON raw data
            self.emit("raw", raw_message)
            return

        # If this is a response (id present), satisfy waiting send_and_wait
        if isinstance(data, dict) and "id" in data and data["id"] is not None:
            mid = data["id"]
            # store response for send_and_wait
            self._responses[mid] = data
            ev = self._resp_events.get(mid)
            if ev:
                ev.set()
            # Try to extract pow columns from response envelopes, e.g.:
            #  - data['result']['success'][i]['cols']
            #  - data['result']['cols']
            #  - top-level data['cols']
            try:
                # top-level cols
                if isinstance(data.get("cols"), list):
                    self._pow_cols = data.get("cols")

                # result-level
                r = data.get("result")
                if isinstance(r, dict):
                    # result may contain 'cols' directly
                    if isinstance(r.get("cols"), list):
                        self._pow_cols = r.get("cols")
                    # or a 'success' list with items that contain 'cols'
                    success = r.get("success")
                    if isinstance(success, (list, tuple)):
                        for item in success:
                            if isinstance(item, dict) and isinstance(item.get("cols"), list):
                                self._pow_cols = item.get("cols")
                                break
            except Exception:
                # non-fatal: don't let a parsing failure stop responses
                pass

            # emit response for any listeners
            self.emit("response", data)
            return

        # At this point, message is streaming data (no id), emit stream event first
        self.emit("stream", data)

        # Normalize streaming shapes and emit specialized events
        if not isinstance(data, dict):
            # nothing more to do for non-dict streaming messages
            return

        # If message contains top-level 'cols' (some wrappers send that)
        try:
            if "cols" in data and isinstance(data["cols"], list):
                self._pow_cols = data["cols"]
        except Exception:
            pass

        # data may contain result envelope for streaming too (sometimes)
        try:
            if "result" in data and isinstance(data["result"], dict):
                r = data["result"]
                if isinstance(r.get("cols"), list):
                    self._pow_cols = r.get("cols")
                # also check success list in result (similar to subscription reply)
                success = r.get("success")
                if isinstance(success, (list, tuple)):
                    for item in success:
                        if isinstance(item, dict) and isinstance(item.get("cols"), list):
                            self._pow_cols = item.get("cols")
                            break
        except Exception:
            pass

        # If there's a 'pow' key, normalize payload and emit 'pow'
        if "pow" in data:
            payload = data["pow"]
            # If payload is a dict already, possibly contains 'cols'/'data' shape
            if isinstance(payload, dict):
                # handle {'cols': [...], 'data': [[...], ...]} style inside pow
                if "cols" in payload and isinstance(payload.get("cols"), list) and "data" in payload:
                    cols = payload.get("cols")
                    rows = payload.get("data") or []
                    if rows and isinstance(rows[0], (list, tuple)) and len(rows[0]) == len(cols):
                        mapped = dict(zip(cols, rows[0]))
                        self._pow_cols = cols  # learn cols
                        self.emit("pow", mapped)
                        return
                # if 'pow' contains a dict of named channels, emit it
                if all(not isinstance(v, (list, tuple, dict)) for v in payload.values()):
                    # already normalized dict
                    self.emit("pow", payload)
                    return
                # if it's nested like {'pow': [{'cols':..., 'data':[...]}, ...]}
                if isinstance(payload, list) and payload:
                    first = payload[0]
                    if isinstance(first, dict) and "cols" in first:
                        cols = first.get("cols")
                        data_rows = first.get("data") or []
                        if data_rows and isinstance(data_rows[0], (list, tuple)) and len(data_rows[0]) == len(cols):
                            mapped = dict(zip(cols, data_rows[0]))
                            self._pow_cols = cols
                            self.emit("pow", mapped)
                            return
                # fallback: emit payload as-is
                self.emit("pow", payload)
                return

            # If payload is a list of numeric values and we know cols -> map
            if isinstance(payload, (list, tuple)) and hasattr(self, "_pow_cols") and self._pow_cols:
                try:
                    # sometimes payload is nested like [[...]]
                    vals = payload[0] if (len(payload) == 1 and isinstance(payload[0], (list, tuple))) else payload
                    if isinstance(vals, (list, tuple)) and len(vals) == len(self._pow_cols):
                        mapped = dict(zip(self._pow_cols, vals))
                        self.emit("pow", mapped)
                        return
                except Exception:
                    pass

            # Fallback: emit pow raw payload
            self.emit("pow", payload)
            return

        # also forward sys messages if present
        if "sys" in data:
            self.emit("sys", data["sys"])


