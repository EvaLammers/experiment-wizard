import os
import time
import threading
import logging
import csv
from PyQt5 import QtCore, QtGui, QtWidgets, QtMultimedia, QtMultimediaWidgets
from cortex import CortexClient
from gui import slideshowUi  # your UI class
import datetime
from settings import Settings
from dotenv import load_dotenv, find_dotenv

logging.basicConfig(level=logging.DEBUG, format="%(asctime)s %(levelname)s: %(message)s")


class VideoPlayer(QtWidgets.QWidget):
    finished = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.player = QtMultimedia.QMediaPlayer(None, QtMultimedia.QMediaPlayer.VideoSurface)
        self.video_widget = QtMultimediaWidgets.QVideoWidget()
        layout = QtWidgets.QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.video_widget)
        self.setLayout(layout)
        self.player.setVideoOutput(self.video_widget)
        self.player.mediaStatusChanged.connect(self._check_finished)

    def play(self, filepath):
        url = QtCore.QUrl.fromLocalFile(filepath)
        media = QtMultimedia.QMediaContent(url)
        self.player.setMedia(media)
        self.player.play()
        self.showFullScreen()

    def stop(self):
        self.player.stop()
        self.hide()

    def _check_finished(self, status):
        if status == QtMultimedia.QMediaPlayer.EndOfMedia:
            self.finished.emit()
            self.hide()

class slideshow(QtWidgets.QDialog, slideshowUi):
    # keep these — used by entityAdder file dialog filter
    movietypes = "*.mp4 *.avi *.mov *.mkv"
    audiotypes = "*.mp3 *.wav *.ogg"

    def __init__(self, parent=None, settings=None, record_time=-1, app=None):
        # signature must accept parent kwarg as ExperimentWizard calls it that way
        super(slideshow, self).__init__(parent)

        # -------------------------
        # Load .env early (so Settings/Cortex credentials are available)
        # -------------------------
        from dotenv import load_dotenv, find_dotenv
        dotenv_path = find_dotenv()
        if dotenv_path:
            load_dotenv(dotenv_path, override=True)
            logging.debug(".env loaded from: %s", dotenv_path)
        else:
            logging.debug(".env not found via find_dotenv(); relying on environment variables.")

        # -------------------------
        # UI setup (old/new signatures)
        # -------------------------
        try:
            # Most generated UIs want the instance as parent
            self.setupUi(self)
        except TypeError:
            # fallback for older forms
            self.setupUi()

        # -------------------------
        # Basic attributes
        # -------------------------
        self.parent = parent
        self.settings = settings
        self.record_time = record_time
        self.app = app

        self.images = []           # [{'path':..., 'name':..., 'attributes': [...]}, ...]
        self.atImage = 0
        self.response = 'None'
        self.responsetime = 0
        self.displaytime = time.perf_counter()
        self.alldata = []          # per-stimulus metadata
        self.eeg_data = []         # collected EEG samples: dicts with 'time','sample','stimulus_index'
        self.movieSegment = 0
        self.movieSamples = 0

        # Timers & video player
        self.timer = QtCore.QTimer(self)
        self.countdownTimer = QtCore.QTimer(self)
        self.movieSegmentTimer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_image)

        self.vp = VideoPlayer(self)
        # keep same callback name used earlier
        try:
            self.vp.finished.connect(self.on_video_finished)
        except Exception:
            # if video player uses a different signal, ignore for now
            pass

        # resolution
        try:
            self.resolution = QtWidgets.QDesktopWidget().availableGeometry()
        except Exception:
            self.resolution = QtWidgets.QApplication.primaryScreen().availableGeometry()

        # -------------------------
        # Output directory per run (keeps recordings organized)
        # -------------------------
        run_stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base_recordings = os.path.join(os.getcwd(), "recordings")
        self.outputdir = os.path.join(base_recordings, run_stamp)
        os.makedirs(self.outputdir, exist_ok=True)
        logging.info("Output directory set to: %s", self.outputdir)

        # -------------------------
        # Cortex state placeholders
        # -------------------------
        self.client = None         # actual CortexClient instance
        self.cortex_token = None
        self.session_id = None
        self.headset_id = None
        self._listener_thread = None
        self._listener_stop = threading.Event()
        self._using_event_callback = False  # if client supports client.on('pow', callback)

        # -------------------------
        # Load stimuli (fixes missing method error)
        # -------------------------
        self.load_stimuli()

        # -------------------------
        # Cortex authentication & listener start
        # -------------------------
        try:
            ok = self.authenticate_cortex()
            if ok:
                logging.info("Cortex authentication completed; listener active (if available).")
            else:
                logging.warning("Cortex authentication failed or skipped; EEG will not be recorded.")
        except Exception as e:
            logging.exception("Cortex authentication raised unexpected error: %s", e)
            logging.warning("Continuing without EEG recording.")

        logging.info("Slideshow initialized. Valid images: %d", len(self.images))

        # If no images, show friendly message; otherwise start slideshow (with optional countdown)
        if not self.images:
            logging.warning("No valid images to show.")
            try:
                self.disp.setText("No stimuli found.")
            except Exception:
                pass
        else:
            # interval: try settings.millisPerImg (ms) else UI durationSpinbox (seconds)
            try:
                if self.settings and hasattr(self.settings, "millisPerImg"):
                    interval_ms = int(self.settings.millisPerImg)
                else:
                    interval_ms = int(self.parent.ui.durationSpinbox.value() * 1000)
            except Exception:
                interval_ms = 2000
            logging.info("Starting slideshow with interval %d ms", interval_ms)

            # optional countdown
            try:
                countdown_seconds = int(getattr(self.settings, "countdownFrom", 0))
                if countdown_seconds > 0:
                    self.countdown(countdown_seconds)
            except Exception:
                pass

            # start immediate first image, then timer
            self.atImage = 0
            self.update_image()
            self.timer.start(interval_ms)


    # -------------------------
    # load_stimuli: populate self.images from self.settings.stimuli
    # -------------------------
    def load_stimuli(self):
        """Populate self.images from self.settings.stimuli, skipping missing files."""
        self.images = []
        if not self.settings:
            return
        for stim in getattr(self.settings, "stimuli", []):
            path = str(getattr(stim, "name", "")).strip()
            attrs = getattr(stim, "attributes", [])
            if path and os.path.exists(path):
                self.images.append({"path": path, "name": os.path.basename(path), "attributes": attrs})
            else:
                logging.warning("Slideshow: missing stimulus file, skipping: %s", path)


    # -------------------------
    # Authentication flow in its own function
    # -------------------------
    def authenticate_cortex(self, timeout=8.0):
        """
        Authenticate with Cortex and (if successful) start a listener for pow stream.
        Returns True if the setup succeeded (and a listener started), False otherwise.
        This is defensive: it handles different CortexClient wrapper styles.
        """
        # Resolve credentials: Settings -> .env -> os.environ
        client_id = None
        client_secret = None
        license_id = None

        try:
            if self.settings:
                client_id = getattr(self.settings, "CORTEX_CLIENT_ID", None)
                client_secret = getattr(self.settings, "CORTEX_CLIENT_SECRET", None)
                license_id = getattr(self.settings, "LICENSE_ID", None)
        except Exception:
            pass

        # fallback to environment
        if not client_id:
            client_id = os.environ.get("CORTEX_CLIENT_ID") or os.environ.get("CLIENT_ID") or os.environ.get("CLIENTID")
        if not client_secret:
            client_secret = os.environ.get("CORTEX_CLIENT_SECRET") or os.environ.get("CLIENT_SECRET") or os.environ.get("CLIENTSECRET")
        if not license_id:
            license_id = os.environ.get("LICENSE_ID")

        logging.debug("Resolved Cortex credentials: id=%s secret=%s", bool(client_id), bool(client_secret))

        if not client_id or not client_secret:
            logging.warning("Missing Cortex credentials; skipping CortexClient creation.")
            return False

        # Create client instance (try common constructor signatures)
        try:
            try:
                # Many examples use ssl_verify / ca_certs args
                self.client = CortexClient(ssl_verify=False, ca_certs=None)
            except TypeError:
                # try without those args
                self.client = CortexClient()
            logging.debug("CortexClient instance created.")
        except Exception as e:
            logging.exception("Failed to instantiate CortexClient: %s", e)
            self.client = None
            return False

        # Open web socket / connection
        try:
            if hasattr(self.client, "open"):
                logging.debug("Opening Cortex WebSocket connection...")
                self.client.open()
                # give it a short moment for the socket to establish
                time.sleep(0.15)
            else:
                logging.debug("CortexClient has no open() method; continuing (wrapper may auto-open).")
        except Exception as e:
            logging.exception("Failed while opening Cortex connection: %s", e)
            return False

        # Next: request access and authorize (wrapper might be synchronous)
        try:
            # request_access -> authorize -> get cortex_token
            cortex_token = None

            if hasattr(self.client, "request_access"):
                logging.debug("Requesting access...")
                try:
                    resp = self.client.request_access(client_id, client_secret, timeout=timeout)
                    logging.debug("request_access response: %s", resp)
                except TypeError:
                    resp = self.client.request_access(client_id, client_secret)
                # some wrappers return dict, some None; we don't rely on resp beyond logging

            # authorize
            if hasattr(self.client, "authorize"):
                logging.debug("Authorizing...")
                try:
                    auth_resp = self.client.authorize(client_id, client_secret, license_id=license_id, debit=1, timeout=timeout)
                except TypeError:
                    auth_resp = self.client.authorize(client_id, client_secret)
                logging.debug("authorize response: %s", auth_resp)

                # extract cortex_token if possible
                if isinstance(auth_resp, dict) and "result" in auth_resp:
                    cortex_token = auth_resp["result"].get("cortexToken") or auth_resp["result"].get("token")
                elif isinstance(auth_resp, dict) and "cortexToken" in auth_resp:
                    cortex_token = auth_resp.get("cortexToken")
                # else some wrappers might return a string token directly:
                if not cortex_token and isinstance(auth_resp, str):
                    cortex_token = auth_resp

            # fallback: some wrappers return token from request_access; check resp
            if not cortex_token:
                if isinstance(resp, dict) and "result" in resp:
                    cortex_token = resp["result"].get("cortexToken")

            if not cortex_token:
                logging.warning("No cortex_token obtained from authorize(). Some wrappers may not return it; proceeding but later API calls may fail.")
            else:
                self.cortex_token = cortex_token
                logging.info("Cortex authorized. Token acquired.")

        except Exception as e:
            logging.exception("Cortex request_access/authorize failed: %s", e)
            # continue; we might still be able to query headsets with alternate flows
            return False

        # Query headsets and create session
        try:
            headset_id = None
            if hasattr(self.client, "query_headsets"):
                logging.debug("Querying headsets...")
                try:
                    q_resp = self.client.query_headsets(timeout=5.0)
                except TypeError:
                    q_resp = self.client.query_headsets()
                logging.debug("query_headsets response: %s", q_resp)
                # try to extract headset id
                if isinstance(q_resp, dict) and "result" in q_resp and q_resp["result"]:
                    headsets = q_resp["result"]
                    headset_id = headsets[0].get("id") if isinstance(headsets[0], dict) else headsets[0]
                elif isinstance(q_resp, list) and q_resp:
                    # some wrappers return list of dicts directly
                    first = q_resp[0]
                    if isinstance(first, dict):
                        headset_id = first.get("id")
                    else:
                        headset_id = first
            else:
                logging.debug("Cortex client has no query_headsets() method.")

            if not headset_id:
                logging.warning("No headset id found from query_headsets(); continuing but streaming may fail.")
            else:
                self.headset_id = headset_id
                logging.info("Using headset: %s", headset_id)

            # create/open session
            if hasattr(self.client, "create_session"):
                logging.debug("Creating session...")
                try:
                    sess_resp = self.client.create_session(self.cortex_token, headset_id, status="open", timeout=5.0)
                except TypeError:
                    sess_resp = self.client.create_session(self.cortex_token, headset_id, status="open")
                logging.debug("create_session response: %s", sess_resp)
                if isinstance(sess_resp, dict) and "result" in sess_resp:
                    self.session_id = sess_resp["result"].get("id") or sess_resp["result"]
                elif isinstance(sess_resp, str):
                    self.session_id = sess_resp
                elif isinstance(sess_resp, dict) and "id" in sess_resp:
                    self.session_id = sess_resp.get("id")
                logging.info("Cortex session created: %s", self.session_id)
            else:
                logging.debug("Cortex client has no create_session() method; session_id remains None.")

        except Exception as e:
            logging.exception("Failed during query_headsets/create_session: %s", e)
            # still continue to subscribe attempt; but indicate failure
            # don't return immediately because some wrappers have alternative flows

        # Subscribe to streams (prefer pow)
        try:
            subscribed = False
            if hasattr(self.client, "subscribe"):
                logging.debug("Attempting subscribe(...)")
                try:
                    sub_resp = self.client.subscribe(self.cortex_token, self.session_id, ["pow"], timeout=5.0)
                except TypeError:
                    sub_resp = self.client.subscribe(self.cortex_token, self.session_id, ["pow"])
                logging.debug("subscribe response: %s", sub_resp)
                subscribed = True
            elif hasattr(self.client, "sub_request"):
                logging.debug("Attempting sub_request(['pow'])")
                try:
                    self.client.sub_request(["pow"])
                except Exception as e:
                    logging.debug("sub_request raised: %s", e)
                subscribed = True
            else:
                logging.debug("No subscribe/sub_request method available on Cortex client wrapper.")
            if subscribed:
                logging.info("Subscribed to pow stream (if the API supports it).")
        except Exception as e:
            logging.exception("Error while trying to subscribe to pow: %s", e)

        # Register callback if client supports events, else start a polling listener thread
        try:
            if hasattr(self.client, "on"):
                # register event callback for 'pow' (many wrappers emit 'pow' event)
                try:
                    self.client.on("pow", self._on_pow_event)
                    self._using_event_callback = True
                    logging.info("Registered event callback for 'pow' on Cortex client.")
                    # don't start polling thread in this case
                except Exception as e:
                    logging.debug("client.on('pow') registration failed: %s", e)
                    self._using_event_callback = False

            if not self._using_event_callback:
                # Start a listener thread that polls get_data() if available
                if hasattr(self.client, "get_data") or hasattr(self.client, "recv") or hasattr(self.client, "get"):
                    self._listener_stop.clear()
                    self._listener_thread = threading.Thread(target=self.cortex_listener_loop, daemon=True)
                    self._listener_thread.start()
                    logging.info("Cortex listener thread started.")
                else:
                    logging.warning("Cortex wrapper has no event or polling API that we recognize; incoming pow may not be captured.")
        except Exception as e:
            logging.exception("Failed to register pow callback or start listener thread: %s", e)

        return True


    # -------------------------
    # Event-based handler if client supports .on('pow', callback)
    # -------------------------
    def _on_pow_event(self, payload):
        """Callback for wrappers that emit 'pow' payloads via event callbacks."""
        try:
            ts = time.time()
            # payload format varies; store raw for now
            self.eeg_data.append({"time": ts, "sample": payload, "stimulus_index": None})
            logging.debug("Pow event appended (time=%f) keys=%s", ts, getattr(payload, "keys", lambda: None)())
        except Exception as e:
            logging.exception("Error in _on_pow_event: %s", e)


    # -------------------------
    # Polling listener (fallback)
    # -------------------------
    def cortex_listener_loop(self):
        """
        Polling listener for wrappers that provide get_data()/recv/get() etc.
        It never raises exceptions to the UI thread; it runs as a daemon thread.
        """
        logging.info("Cortex listener thread started.")
        if not self.client:
            logging.warning("No Cortex client present in cortex_listener_loop(); exiting thread.")
            return

        try:
            # If wrapper requires an open() call for continuous reading, ensure socket opened
            if hasattr(self.client, "open"):
                try:
                    self.client.open()
                except Exception:
                    pass

            while not self._listener_stop.is_set():
                try:
                    data = None
                    # Prefer get_data with timeout if available
                    if hasattr(self.client, "get_data"):
                        try:
                            data = self.client.get_data(timeout=0.1)
                        except TypeError:
                            data = self.client.get_data()
                    elif hasattr(self.client, "recv"):
                        # some websockets expose a recv() that returns messages
                        try:
                            data = self.client.recv(timeout=0.1)
                        except TypeError:
                            data = self.client.recv()
                    elif hasattr(self.client, "get"):
                        try:
                            data = self.client.get(timeout=0.1)
                        except TypeError:
                            data = self.client.get()
                    else:
                        # nothing we can poll, sleep and continue
                        time.sleep(0.1)
                        continue

                    if not data:
                        continue

                    # Try to normalize different wrapper payloads
                    ts = time.time()
                    sample = None
                    # Common wrapper format: {'pow': {...}} or [{'pow': {...}, 'sid':..., ...}, ...]
                    if isinstance(data, dict) and "pow" in data:
                        sample = data["pow"]
                    elif isinstance(data, list):
                        # sometimes get_data returns a list of events; find first pow-containing element
                        found = None
                        for item in data:
                            if isinstance(item, dict) and "pow" in item:
                                found = item["pow"]
                                break
                        if found is not None:
                            sample = found
                        else:
                            # as a final fallback, append raw list
                            sample = data
                    else:
                        # direct sample
                        sample = data

                    # save whatever sample we have (so you can inspect later)
                    self.eeg_data.append({"time": ts, "sample": sample, "stimulus_index": None})
                    logging.debug("EEG sample appended (time=%f) sample_type=%s", ts, type(sample).__name__)

                except Exception as inner_e:
                    # Keep running: log and sleep briefly
                    logging.exception("Error while reading Cortex data: %s", inner_e)
                    time.sleep(0.05)
        except Exception as e:
            logging.exception("Cortex listener exiting with error: %s", e)
        finally:
            logging.info("Cortex listener thread terminating.")


    # -------------------------
    # update_image (unchanged logic plus debug logging)
    # -------------------------
    def update_image(self):
        """Show next stimulus image, record metadata, and mark EEG association."""
        if self.atImage >= len(self.images):
            logging.info("Slideshow: reached end of images. Closing.")
            self.quitApp()
            return

        image = self.images[self.atImage]
        filepath = image["path"]
        logging.debug("Slideshow: showing %s (index %d/%d)", filepath, self.atImage, len(self.images))

        # Display the stimulus
        try:
            if filepath.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")):
                pixmap = QtGui.QPixmap(filepath)
                if pixmap.isNull():
                    logging.error("QPixmap failed to load image (isNull): %s", filepath)
                    self.disp.setText("Failed to load image:\n" + os.path.basename(filepath))
                else:
                    scaled = pixmap.scaled(self.resolution.size(), QtCore.Qt.KeepAspectRatio)
                    self.disp.setPixmap(scaled)
                    self.displaytime = time.perf_counter()
            elif filepath.lower().endswith((".mp4", ".avi", ".mov", ".mkv")):
                logging.debug("Slideshow: sending file to VideoPlayer: %s", filepath)
                self.vp.play(filepath)
            else:
                logging.warning("Unsupported file type for slideshow: %s", filepath)
                self.disp.setText("Unsupported file:\n" + os.path.basename(filepath))
        except Exception as e:
            logging.exception("Error while displaying stimulus: %s", e)
            try:
                self.disp.setText("Error showing stimulus")
            except Exception:
                pass

        # Record metadata for this stimulus
        stimdata = {
            "channels": {},  # reserved
            "attributes": image.get("attributes", []),
            "response": self.response,
            "responsetime": self.responsetime,
            "name": image.get("name", filepath),
        }
        self.alldata.append(stimdata)

        # Mark EEG samples as belonging to this stimulus (first unassigned samples)
        assigned = 0
        for s in self.eeg_data:
            if s.get("stimulus_index") is None:
                s["stimulus_index"] = self.atImage
                assigned += 1
                # don't mark all historical samples if you prefer; here we mark until now
        if assigned:
            logging.debug("Assigned %d EEG samples to stimulus %d", assigned, self.atImage)

        self.atImage += 1


    # -------------------------
    # Quit / cleanup: save metadata + EEG + close cortex session/client
    # -------------------------
    def quitApp(self):
        """Stop timers, video, save metadata + EEG to CSV, close Cortex session/client."""
        try:
            for attr in ["timer", "countdownTimer", "movieSegmentTimer"]:
                t = getattr(self, attr, None)
                if t:
                    t.stop()
            if hasattr(self, "vp"):
                try:
                    self.vp.stop()
                except Exception:
                    pass
        except Exception:
            pass

        # Ensure output directory exists
        try:
            os.makedirs(self.outputdir, exist_ok=True)
        except Exception as e:
            logging.warning("Could not ensure output directory exists: %s", e)

        timestamp = int(time.time())

        # -------------------------
        # Save metadata CSV
        # -------------------------
        meta_file = os.path.join(self.outputdir, f"metadata_{timestamp}.csv")
        try:
            with open(meta_file, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["stimulus_index", "name", "attributes", "response", "responsetime"],
                )
                writer.writeheader()
                for idx, stim in enumerate(self.alldata):
                    writer.writerow(
                        {
                            "stimulus_index": idx,
                            "name": stim.get("name", ""),
                            "attributes": ";".join(stim.get("attributes", [])) if stim.get("attributes") else "",
                            "response": stim.get("response", ""),
                            "responsetime": stim.get("responsetime", 0),
                        }
                    )
            logging.info("Metadata saved to %s", meta_file)
        except Exception as e:
            logging.exception("Failed to save metadata: %s", e)

        # -------------------------
        # Save EEG CSV (robust fieldname handling)
        # -------------------------
        try:
            if self.eeg_data:
                # collect all channel keys from dict samples
                all_chan_keys = []
                has_raw_sample = False
                for s in self.eeg_data:
                    sample = s.get("sample")
                    if isinstance(sample, dict):
                        for k in sample.keys():
                            if k not in all_chan_keys:
                                all_chan_keys.append(k)
                    else:
                        # mark that we saw at least one non-dict sample -> need raw_sample column
                        has_raw_sample = True

                # build fieldnames: stimulus_index, time, then channel keys, optionally raw_sample
                fieldnames = ["stimulus_index", "time"] + all_chan_keys
                if has_raw_sample:
                    # include raw_sample column to hold non-dict samples as strings
                    if "raw_sample" not in fieldnames:
                        fieldnames.append("raw_sample")

                eeg_file = os.path.join(self.outputdir, f"eeg_{timestamp}.csv")
                with open(eeg_file, "w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for s in self.eeg_data:
                        row = {"stimulus_index": s.get("stimulus_index", -1), "time": s.get("time", "")}
                        sample = s.get("sample")
                        if isinstance(sample, dict):
                            # only include keys that are in fieldnames (avoid accidental extras)
                            for k, v in sample.items():
                                if k in fieldnames:
                                    row[k] = v
                                else:
                                    # if somehow there are extra keys, skip or optionally log
                                    pass
                        else:
                            # store raw sample under raw_sample column (stringified)
                            if "raw_sample" in fieldnames:
                                row["raw_sample"] = str(sample)
                            else:
                                # fallback: add to time column as a debug string (shouldn't happen)
                                row["raw_sample"] = str(sample)

                        # Ensure writer doesn't get keys not in fieldnames -> writerow will error otherwise
                        writer.writerow(row)
                logging.info("EEG data saved to %s", eeg_file)
            else:
                logging.info("No EEG samples to save.")
        except Exception as e:
            logging.exception("Failed to save EEG data: %s", e)

        # -------------------------
        # Stop listener thread / callbacks and close Cortex client as best effort
        # -------------------------
        try:
            # stop polling thread if present
            if getattr(self, "_listener_thread", None) and getattr(self, "_listener_thread", None).is_alive():
                logging.info("Stopping Cortex listener thread...")
                try:
                    self._listener_stop.set()
                    self._listener_thread.join(timeout=1.0)
                except Exception as e:
                    logging.debug("Error while joining listener thread: %s", e)

            # close session/client if present
            client = getattr(self, "client", None) or getattr(self, "cortex", None)
            if client:
                try:
                    logging.info("Closing Cortex session...")
                    # try a few patterns used by wrappers
                    if getattr(self, "session_id", None):
                        try:
                            if hasattr(client, "update_session"):
                                client.update_session(self.cortex_token, self.session_id, status="close")
                            elif hasattr(client, "close_session"):
                                client.close_session(self.cortex_token, self.session_id)
                            elif hasattr(client, "updateSession"):
                                client.updateSession(self.cortex_token, self.session_id, status="close")
                        except Exception as e:
                            logging.debug("Session close/update raised: %s", e)
                    # finally close client
                    logging.info("Closing Cortex client...")
                    if hasattr(client, "close"):
                        try:
                            client.close()
                        except Exception:
                            # some clients may raise on close; ignore
                            pass
                    elif hasattr(client, "disconnect"):
                        try:
                            client.disconnect()
                        except Exception:
                            pass
                except Exception as e:
                    logging.warning("Failed to close Cortex client cleanly: %s", e)
        except Exception:
            pass

        try:
            self.close()
        except Exception:
            pass


