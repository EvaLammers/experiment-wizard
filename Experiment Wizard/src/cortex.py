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
        If message has 'id' -> it's a response to a request. Set the waiting event.
        Otherwise emit 'stream' and stream-specific events like 'pow'.
        """
        try:
            data = json.loads(raw_message)
        except Exception:
            self.emit("raw", raw_message)
            return

        # If response with id -> satisfy waiting event
        if isinstance(data, dict) and "id" in data and data["id"] is not None:
            mid = data["id"]
            self._responses[mid] = data
            ev = self._resp_events.get(mid)
            if ev:
                ev.set()
            self.emit("response", data)
            return

        # Streaming data
        self.emit("stream", data)

        if isinstance(data, dict):
            # If pow key present, emit pow payload
            if "pow" in data:
                self.emit("pow", data["pow"])
            # If 'sys' present we forward it too
            if "sys" in data:
                self.emit("sys", data["sys"])
