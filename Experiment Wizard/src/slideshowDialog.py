import os
import time
import threading
import logging
import csv
from PyQt5 import QtCore, QtGui, QtWidgets, QtMultimedia, QtMultimediaWidgets
from cortex import CortexClient
from gui import slideshowUi  # your UI class
import datetime
import vlc

from settings import Settings
from dotenv import load_dotenv, find_dotenv

logging.basicConfig(level=logging.DEBUG, format="%(asctime)s %(levelname)s: %(message)s")




class VideoPlayer(QtWidgets.QWidget):
    finished = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.instance = vlc.Instance()
        self.media_player = self.instance.media_player_new()

        self.setAttribute(QtCore.Qt.WA_OpaquePaintEvent)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground)

        layout = QtWidgets.QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)

        # We use this widget itself as the video surface
        self.winId()  # ensure it has a window ID

        if os.name == "nt":  # Windows
            self.media_player.set_hwnd(int(self.winId()))
        else:
            self.media_player.set_xwindow(int(self.winId()))

        # Hook end-of-media event
        events = self.media_player.event_manager()
        events.event_attach(
            vlc.EventType.MediaPlayerEndReached,
            self._on_finished
        )

    def play(self, filepath):
        media = self.instance.media_new(filepath)
        self.media_player.set_media(media)
        self.media_player.play()
        self.show()

    def stop(self):
        self.media_player.stop()
        self.hide()

    def _on_finished(self, event):
        # Emit Qt signal from main thread safely
        QtCore.QMetaObject.invokeMethod(
            self,
            "_emit_finished",
            QtCore.Qt.QueuedConnection
        )

    @QtCore.pyqtSlot()
    def _emit_finished(self):
        self.finished.emit()

class slideshow(QtWidgets.QDialog):
    # keep these — used by entityAdder file dialog filter
    movietypes = "*.mp4 *.avi *.mov *.mkv"
    audiotypes = "*.mp3 *.wav *.ogg"

    def __init__(self, parent=None, settings=None, record_time=-1, app=None):
        # signature must accept parent kwarg as ExperimentWizard calls it that way
        super(slideshow, self).__init__(parent)  # initialize QDialog base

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

        self.client_id = os.getenv("CORTEX_CLIENT_ID")
        self.client_secret = os.getenv("CORTEX_CLIENT_SECRET")

        # -------------------------
        # Basic attributes
        # -------------------------
        self.parent = parent
        self.settings = settings
        self.record_time = record_time
        self.app = app

        self.images = []  # [{'path':..., 'name':..., 'attributes': [...]}, ...]
        self.atImage = 0
        self.response = 'None'
        self.responsetime = 0
        self.displaytime = time.perf_counter()
        self.alldata = []  # per-stimulus metadata
        self.eeg_data = []  # collected EEG samples: dicts with 'time','sample','stimulus_index'
        self.movieSegment = 0
        self.movieSamples = 0

        # Timers & video player
        self.timer = QtCore.QTimer(self)
        self.countdownTimer = QtCore.QTimer(self)
        self.movieSegmentTimer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_image)

        self._pow_cols = None  # will hold list of channel names when we learn them

        self.vp = VideoPlayer(self)
        try:
            self.vp.finished.connect(self.on_video_finished)
        except Exception:
            pass

        # resolution
        try:
            self.resolution = QtWidgets.QDesktopWidget().availableGeometry()
        except Exception:
            self.resolution = QtWidgets.QApplication.primaryScreen().availableGeometry()

        # -------------------------
        # Output directory per run
        # -------------------------
        run_stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base_recordings = os.path.join(os.getcwd(), "recordings")
        self.outputdir = os.path.join(base_recordings, run_stamp)
        os.makedirs(self.outputdir, exist_ok=True)
        logging.info("Output directory set to: %s", self.outputdir)

        # -------------------------
        # Cortex state placeholders
        # -------------------------
        self.client = CortexClient(url="wss://localhost:6868", ssl_verify=False)
        self.cortex_token = None
        self.session_id = None
        self.headset_id = None
        self._listener_thread = None
        self._listener_stop = threading.Event()
        self._using_event_callback = False

        # -------------------------
        # Load stimuli
        # -------------------------
        self.load_stimuli()

        # -------------------------
        # Compute durations from settings/UI (so we pass correct values into UI init)
        # -------------------------
        stimulus_duration = 2000
        interval_duration = 0
        background_color = "Grey"
        try:
            if self.settings and hasattr(self.settings, "millisPerImg") and self.settings.millisPerImg:
                stimulus_duration = int(self.settings.millisPerImg)
            elif self.parent and hasattr(self.parent, "ui") and hasattr(self.parent.ui, "durationSpinbox"):
                stimulus_duration = int(self.parent.ui.durationSpinbox.value() * 1000)
        except Exception:
            stimulus_duration = 2000

        try:
            if self.parent and hasattr(self.parent, "ui") and hasattr(self.parent.ui, "intervalSpinbox"):
                interval_duration = int(self.parent.ui.intervalSpinbox.value() * 1000)
        except Exception:
            interval_duration = 0

        try:
            if self.parent and hasattr(self.parent, "ui") and hasattr(self.parent.ui, "backgroundColorComboBox"):
                background_color = str(self.parent.ui.backgroundColorComboBox.currentText())
        except Exception:
            background_color = "Grey"

        # -------------------------
        # Initialize slideshowUi now (creates self.disp / self.label etc.)
        # Important: call explicitly because slideshowUi is a plain object-class __init__
        # -------------------------
        try:
            # prepare simple list of image paths (slideshowUi accepts stimuli arg)
            image_paths = [img["path"] for img in self.images]
        except Exception:
            image_paths = []

        try:
            # This explicit call is safe with your current gui.py slideshowUi(object) definition.
            slideshowUi.__init__(
                self,
                stimuli=image_paths,
                stimulus_duration=stimulus_duration,
                interval_duration=interval_duration,
                background_color=background_color,
                parent=self
            )
        except Exception as e:
            logging.exception("Failed to initialize slideshow UI: %s", e)
            # continue — update_image() has defensive code and will handle missing disp if necessary

        # -------------------------
        # Cortex authentication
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

        # -------------------------
        # Interval settings (these remain the attributes used by update_image)
        # -------------------------
        try:
            self.interval_ms = int(stimulus_duration)
            self.interval_gap_ms = int(interval_duration)
        except Exception:
            self.interval_ms = 2000
            self.interval_gap_ms = 0

        logging.info("Starting slideshow with interval %d ms, gap %d ms",
                     self.interval_ms, self.interval_gap_ms)

        # optional countdown
        try:
            countdown_seconds = int(getattr(self.settings, "countdownFrom", 0))
            if countdown_seconds > 0:
                self.countdown(countdown_seconds)
        except Exception:
            pass

        # start immediate first image, then timer
        if not self.images:
            logging.warning("No valid images to show.")
            try:
                # prefer the 'disp' attribute created by slideshowUi; fallback-safe via getattr
                disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                if disp_widget is not None:
                    disp_widget.setText("No stimuli found.")
            except Exception:
                pass
        else:
            self.atImage = 0
            # call update_image() to begin the sequence
            try:
                self.update_image()
            except Exception:
                # if update_image fails because disp missing, try scheduling it after a short delay
                QtCore.QTimer.singleShot(0, self.update_image)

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
    def authenticate_cortex(self, timeout=10.0):
        """
        Authenticate with the Cortex API, ensuring the websocket is open before sending requests.
        """
        import logging, time

        log = logging.getLogger(__name__)

        try:
            self.client.open()
            log.info("Websocket connecting...")

            # --- ensure socket is open ---
            if not self.client.wait_until_open(timeout=timeout):
                raise RuntimeError("WebSocket did not open within timeout")

            log.info("Websocket connected")

            # --- request access ---
            resp = self.client.request_access(self.client_id, self.client_secret, timeout=timeout)
            if not resp or "result" not in resp:
                raise RuntimeError(f"Request access failed: {resp}")
            log.debug("Cortex request_access response: %s", resp)

            # --- authorize ---
            resp = self.client.authorize(self.client_id, self.client_secret, timeout=timeout)
            if not resp or "result" not in resp:
                raise RuntimeError(f"Authorize failed: {resp}")
            self.cortex_token = resp["result"]["cortexToken"]
            log.debug("Cortex authorize response: %s", resp)

            # --- query and connect headset ---
            resp = self.client.query_headsets(timeout=timeout)
            headsets = resp.get("result", [])
            if not headsets:
                raise RuntimeError("No headsets found. Ensure your Emotiv device is connected.")
            headset_id = headsets[0]["id"]
            log.info("Found headset: %s", headset_id)

            resp = self.client.connect_headset(headset_id, timeout=timeout)
            log.debug("Connect headset response: %s", resp)

            # --- create session ---
            resp = self.client.create_session(self.cortex_token, headset_id, timeout=timeout)
            if not resp or "result" not in resp:
                raise RuntimeError(f"Create session failed: {resp}")
            self.session_id = resp["result"]["id"]
            log.info("Created Cortex session: %s", self.session_id)

            # --- subscribe to pow ---
            resp = self.client.subscribe(self.cortex_token, self.session_id, ["pow"], timeout=timeout)
            log.info("Subscribed to pow stream: %s", resp)

            # register pow handler if not already done
            self.client.on("pow", self._on_pow_event)
            log.info("Registered pow event callback")

            return True

        except Exception as e:
            log.error("Cortex authentication failed or skipped; EEG will not be recorded.", exc_info=True)
            return False

    # -------------------------
    # Event-based handler if client supports .on('pow', callback)
    # -------------------------
    def _on_pow_event(self, payload):
        """
        Event callback for Cortex client 'pow' events.
        Append normalized sample or raw payload to self.eeg_data and log arrivals.
        """
        try:
            ts = time.time()
            sample = payload

            # --- small defensive normalization similar to before ---
            if isinstance(sample, dict):
                # unwrap common wrappers
                if 'cols' in sample and 'data' in sample and isinstance(sample['data'], (list, tuple)):
                    cols = sample.get('cols') or []
                    row = sample['data'][0] if sample['data'] else []
                    if isinstance(row, (list, tuple)) and len(row) == len(cols):
                        sample = dict(zip(cols, row))
                if 'pow' in sample and isinstance(sample['pow'], dict):
                    sample = sample['pow']

            if isinstance(sample, (list, tuple)) and getattr(self, "_pow_cols", None):
                if len(sample) == len(self._pow_cols):
                    sample = dict(zip(self._pow_cols, sample))
                elif len(sample) == 1 and isinstance(sample[0], (list, tuple)) and len(sample[0]) == len(
                        self._pow_cols):
                    sample = dict(zip(self._pow_cols, sample[0]))

            if not isinstance(sample, dict):
                raw = repr(sample)
                self.eeg_data.append({"time": ts, "sample": raw, "stimulus_index": None})
                kind = "raw"
            else:
                self.eeg_data.append({"time": ts, "sample": sample, "stimulus_index": None})
                kind = "dict"

            # Increment event counter for diagnostics
            if not hasattr(self, "_pow_received_count"):
                self._pow_received_count = 0
            self._pow_received_count += 1

            # Log concise diagnostic: count, kind, keys (if dict)
            keys = list(sample.keys()) if isinstance(sample, dict) else None
            logging.debug("Pow event #%d received (kind=%s) keys=%s", self._pow_received_count, kind,
                          keys if keys is not None else "<raw>")

        except Exception as e:
            logging.exception("Error in _on_pow_event: %s", e)

    def normalize_sample(self, sample, cols=None):
        """
        Try to coerce `sample` into a dict mapping channel -> value.
        If `cols` (list of channel names) is provided and sample is a list/tuple,
        use that mapping.

        Returns (norm_dict_or_None, raw_str_or_None)
        - norm_dict_or_None: dict(channel->value) when possible
        - raw_str_or_None: string representation when not parseable
        """
        try:
            # If we already have columns and a plain list/tuple of values -> map
            if cols and isinstance(sample, (list, tuple)):
                if len(sample) == len(cols):
                    return dict(zip(cols, sample)), None
                # sometimes sample is nested like [[...]]
                if len(sample) == 1 and isinstance(sample[0], (list, tuple)) and len(sample[0]) == len(cols):
                    return dict(zip(cols, sample[0])), None

            # If sample is dict and includes cols/data
            if isinstance(sample, dict):
                # common shape: {'cols': [...], 'data': [[...], ...]}
                if 'cols' in sample and 'data' in sample:
                    cols_local = sample.get('cols') or cols
                    data = sample.get('data')
                    if isinstance(data, (list, tuple)) and len(data) >= 1:
                        row0 = data[0]
                        if cols_local and isinstance(row0, (list, tuple)) and len(row0) == len(cols_local):
                            return dict(zip(cols_local, row0)), None
                # shape: {'pow': {...}} or {'pow': [{'cols':..., 'data':[...]}, ...]}
                if 'pow' in sample:
                    p = sample['pow']
                    # if pow is list-of-objects, try first
                    if isinstance(p, list) and p:
                        return self.normalize_sample(p[0], cols=cols)
                    if isinstance(p, dict):
                        return self.normalize_sample(p, cols=cols)
                # If already dict of scalars -> accept
                if all(not isinstance(v, (dict, list, tuple)) for v in sample.values()):
                    return sample, None

                # If dict values are lists-of-scalars of correct length -> try flatten
                maybe = {}
                for k, v in sample.items():
                    if isinstance(v, (list, tuple)) and len(v) == 1:
                        maybe[k] = v[0]
                    else:
                        maybe[k] = v
                if all(not isinstance(v, (dict, list, tuple)) for v in maybe.values()):
                    return maybe, None

            # If sample is a list-of-dicts or list-of-pairs -> merge
            if isinstance(sample, (list, tuple)):
                if all(isinstance(x, dict) for x in sample):
                    merged = {}
                    for x in sample:
                        merged.update(x)
                    if all(not isinstance(v, (list, tuple, dict)) for v in merged.values()):
                        return merged, None
                if all(isinstance(x, (list, tuple)) and len(x) == 2 for x in sample):
                    # [('AF3', 0.12), ...]
                    return {str(k): v for k, v in sample}, None

            # Otherwise fallback to raw string
            return None, repr(sample)

        except Exception:
            try:
                return None, repr(sample)
            except Exception:
                return None, "<unprintable sample>"

    # -------------------------
    # Polling listener (fallback)
    # -------------------------
    def cortex_listener_loop(self):
        """
        Polling fallback: if client does not support .on callbacks, try polling get_data/recv/receive.
        This will attempt to extract pow samples, map them to dicts where possible,
        and append the same shape as the event handler: {'time','sample', 'stimulus_index'}.
        """
        logging.info("Cortex polling listener thread started.")
        if not getattr(self, "client", None) and not getattr(self, "cortex", None):
            logging.warning("No Cortex client available for polling; exiting listener.")
            return

        client = getattr(self, "client", None) or getattr(self, "cortex", None)
        sample_count = 0

        try:
            while not getattr(self, "_listener_stop", threading.Event()).is_set():
                data = None
                try:
                    if hasattr(client, "get_data"):
                        # some wrappers accept timeout; try both
                        try:
                            data = client.get_data(timeout=0.1)
                        except TypeError:
                            data = client.get_data()
                    elif hasattr(client, "recv"):
                        try:
                            data = client.recv(timeout=0.1)
                        except TypeError:
                            data = client.recv()
                    elif hasattr(client, "receive"):
                        try:
                            data = client.receive(timeout=0.1)
                        except TypeError:
                            data = client.receive()
                    else:
                        time.sleep(0.1)
                        continue
                except Exception as e_poll:
                    # occasional timeouts or non-fatal errors
                    logging.debug("polling read error (nonfatal): %s", e_poll)
                    time.sleep(0.01)
                    continue

                if not data:
                    continue

                # unwrap singletons
                if isinstance(data, (list, tuple)) and len(data) == 1:
                    data = data[0]

                ts = time.time()

                try:
                    # If wrapper gives a normalized pow dict already:
                    if isinstance(data, dict) and 'pow' in data and isinstance(data['pow'], dict):
                        sample = data['pow']
                        self.eeg_data.append({'time': ts, 'sample': sample, 'stimulus_index': None})
                        sample_count += 1
                        logging.debug("Pow sample (dict) appended (time=%f) keys=%s", ts, list(sample.keys()))
                        continue

                    # If wrapper returns {'cols':..., 'data': [[...]]}
                    if isinstance(data, dict) and 'cols' in data and 'data' in data:
                        cols = data.get('cols') or []
                        rows = data.get('data') or []
                        if rows and isinstance(rows[0], (list, tuple)) and len(rows[0]) == len(cols):
                            row0 = rows[0]
                            sample = dict(zip(cols, row0))
                            # learn cols
                            self._pow_cols = cols
                            self.eeg_data.append({'time': ts, 'sample': sample, 'stimulus_index': None})
                            sample_count += 1
                            logging.debug("Pow sample (from cols/data) appended (time=%f) keys=%s", ts,
                                          list(sample.keys()))
                            continue

                    # If data is list of numeric values and we know cols
                    if isinstance(data, (list, tuple)) and getattr(self, "_pow_cols", None):
                        if len(data) == len(self._pow_cols):
                            sample = dict(zip(self._pow_cols, data))
                            self.eeg_data.append({'time': ts, 'sample': sample, 'stimulus_index': None})
                            sample_count += 1
                            logging.debug("Pow sample (mapped from list) appended (time=%f) keys=%s", ts,
                                          list(sample.keys()))
                            continue
                        if len(data) == 1 and isinstance(data[0], (list, tuple)) and len(data[0]) == len(
                                self._pow_cols):
                            sample = dict(zip(self._pow_cols, data[0]))
                            self.eeg_data.append({'time': ts, 'sample': sample, 'stimulus_index': None})
                            sample_count += 1
                            logging.debug("Pow sample (mapped nested list) appended (time=%f) keys=%s", ts,
                                          list(sample.keys()))
                            continue

                    # Fallback: append as raw repr
                    self.eeg_data.append({'time': ts, 'sample': repr(data), 'stimulus_index': None})
                    sample_count += 1
                    logging.debug("Pow sample appended as raw (time=%f)", ts)

                except Exception as e_proc:
                    logging.exception("Error processing polled pow sample: %s", e_proc)
                    # best-effort raw append
                    try:
                        self.eeg_data.append({'time': ts, 'sample': repr(data), 'stimulus_index': None})
                    except Exception:
                        pass

        except Exception as e:
            logging.exception("Cortex polling listener error: %s", e)

        logging.info("Cortex polling listener exiting (samples=%d)", sample_count)

    def _compute_interval_ms(self):
        """
        Compute inter-stimulus interval (ms).
        Priority:
         1) self.settings.millisPerImg (if present)
         2) parent.ui.durationSpinbox (seconds) * 1000
         3) fallback to 2000 ms
        Also respects 'untilSpacePressed' setting: if that is True we return None.
        """
        try:
            # if user requested 'until space', then no auto-advance
            if getattr(self.settings, "untilSpacePressed", False) or getattr(self.settings, "lastUntilSpace", False):
                logging.debug("untilSpacePressed set; slideshow will not auto-advance.")
                return None
        except Exception:
            pass

        # prefer explicit millisPerImg (ms)
        try:
            if self.settings and hasattr(self.settings, "millisPerImg") and self.settings.millisPerImg:
                return int(self.settings.millisPerImg)
        except Exception:
            pass

        # fallback to UI spinbox seconds
        try:
            if self.parent and hasattr(self.parent, "ui") and hasattr(self.parent.ui, "durationSpinbox"):
                sec = float(self.parent.ui.durationSpinbox.value())
                return int(sec * 1000)
        except Exception:
            pass

        # last fallback
        return 2000

    # -------------------------
    # update_image (unchanged logic plus debug logging)
    # -------------------------
    def update_image(self):
        """Show next stimulus image (or video), record metadata, and mark EEG association."""
        try:
            if self.atImage >= len(self.images):
                logging.info("Slideshow: reached end of images. Closing.")
                # stop any timers and quit
                try:
                    self.timer.stop()
                except Exception:
                    pass
                # Use quitApp to save EEG/metadata
                try:
                    self.quitApp()
                except Exception:
                    try:
                        self.close()
                    except Exception:
                        pass
                return

            image = self.images[self.atImage]
            filepath = image["path"]
            logging.debug("Slideshow: showing %s (index %d/%d)", filepath, self.atImage, len(self.images))

            # Display the stimulus (image or video)
            # Display the stimulus (image or video)
            try:
                if filepath.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")):
                    pixmap = QtGui.QPixmap(filepath)
                    if pixmap.isNull():
                        logging.error("QPixmap failed to load image (isNull): %s", filepath)
                        # fallback message
                        disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                        if disp_widget is not None:
                            disp_widget.setText("Failed to load image:\n" + os.path.basename(filepath))
                    else:
                        scaled = pixmap.scaled(self.resolution.size(), QtCore.Qt.KeepAspectRatio)
                        disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                        if disp_widget is not None:
                            disp_widget.setPixmap(scaled)
                        self.displaytime = time.perf_counter()

                elif filepath.lower().endswith((".mp4", ".avi", ".mov", ".mkv")):
                    logging.debug("Slideshow: playing video: %s", filepath)

                    disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                    if disp_widget is not None:
                        disp_widget.hide()

                    # Make video widget fill the dialog
                    self.vp.setParent(self)
                    self.vp.setGeometry(self.rect())
                    self.vp.show()

                    self.vp.play(filepath)

                else:
                    logging.warning("Unsupported file type for slideshow: %s", filepath)
                    disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                    if disp_widget is not None:
                        disp_widget.setText("Unsupported file:\n" + os.path.basename(filepath))

            except Exception:
                logging.exception("Error while displaying stimulus: %s", filepath)
                disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
                if disp_widget is not None:
                    disp_widget.setText("Error showing stimulus")

            # --- Record metadata for this stimulus (so metadata CSV is complete) ---
            stimdata = {
                "channels": {},  # reserved
                "attributes": image.get("attributes", []),
                "response": self.response,
                "responsetime": self.responsetime,
                "name": image.get("name", filepath),
            }
            self.alldata.append(stimdata)

            # --- Mark EEG samples as belonging to this stimulus (important!) ---
            assigned = 0
            for s in self.eeg_data:
                if s.get("stimulus_index") is None:
                    # assign to the currently-displayed stimulus index
                    s["stimulus_index"] = self.atImage
                    assigned += 1
            if assigned:
                logging.debug("Assigned %d EEG samples to stimulus %d", assigned, self.atImage)

            # Schedule next step: show blank interval after stimulus-duration (self.interval_ms)
            # We do NOT increment atImage here; we increment when advancing after the interval.
            if self.atImage < len(self.images):
                # schedule blank interval after the stimulus display duration
                if self.interval_ms is None:
                    # no auto-advance requested
                    logging.debug("interval_ms is None (untilSpacePressed); not auto-advancing after stimulus.")
                    return

                logging.debug("Scheduling blank interval in %d ms", self.interval_ms)
                QtCore.QTimer.singleShot(int(self.interval_ms), self._show_interval)

        except Exception as e:
            logging.exception("Unexpected error in update_image(): %s", e)

    def _show_interval(self):
        """Display blank screen for interval_gap_ms, then move to next stimulus."""
        try:
            disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
            if disp_widget is not None:
                try:
                    disp_widget.clear()
                    # keep background color visible for the interval
                    if hasattr(self, "_bg_css"):
                        disp_widget.setStyleSheet(f"background-color: {self._bg_css};")
                    else:
                        # best-effort fallback
                        disp_widget.setStyleSheet("background-color: grey;")
                except Exception:
                    pass

            # If there's a gap duration, wait that long then advance; otherwise advance immediately
            if getattr(self, "interval_gap_ms", 0) and int(self.interval_gap_ms) > 0:
                logging.debug("Showing blank interval for %d ms", int(self.interval_gap_ms))
                QtCore.QTimer.singleShot(int(self.interval_gap_ms), self._advance)
            else:
                # no gap -> immediately advance
                self._advance()
        except Exception as e:
            logging.exception("Error in _show_interval(): %s", e)
            # best-effort advance
            try:
                self._advance()
            except Exception:
                pass

    def _advance(self):
        """Increment image index and show next image."""
        try:
            self.atImage += 1
            # if we're using the QTimer-based flow elsewhere, we can reuse update_image directly
            self.update_image()
        except Exception as e:
            logging.exception("Error advancing slideshow: %s", e)

    def _show_stimulus(self):
        """
        Called by slideshowUi (it schedules this via QTimer.singleShot(0, ...)).
        Delegate to the existing update_image() implementation which shows the
        current stimulus and schedules the following interval.
        """
        try:
            # If your update_image expects to display the *current* atImage, ensure
            # atImage is correct. update_image() in your class already increments atImage.
            self.update_image()
        except Exception:
            logging.exception("_show_stimulus failed")


    def on_video_finished(self):
        """Called when VideoPlayer signals finished. Restore UI and advance."""

        logging.debug("Video finished signal received.")

        # --- Restore the image display widget ---
        disp_widget = getattr(self, "disp", None) or getattr(self, "label", None)
        if disp_widget is not None:
            disp_widget.show()

        # Hide the video player
        try:
            self.vp.hide()
        except Exception:
            pass

        # --- Handle advance logic ---

        # If untilSpacePressed → do nothing
        if getattr(self.settings, "untilSpacePressed", False):
            logging.debug("untilSpacePressed set; not auto-advancing after video.")
            return

        if self.interval_ms is None:
            # no interval delay
            self._advance()
            return

        # Schedule next stimulus after interval_ms
        try:
            logging.debug("Scheduling next stimulus after video in %d ms", self.interval_ms)
            QtCore.QTimer.singleShot(self.interval_ms, self._advance)
        except Exception:
            logging.exception("Failed to schedule advance after video; advancing directly.")
            self._advance()

    # -------------------------
    # Quit / cleanup: save metadata + EEG + close cortex session/client
    # -------------------------
    def quitApp(self):
        """Stop timers/video, save metadata + EEG to CSV with per-channel columns when possible."""
        import re
        # stop timers and video
        for attr in ('timer', 'countdownTimer', 'movieSegmentTimer'):
            t = getattr(self, attr, None)
            if t:
                try:
                    t.stop()
                except Exception:
                    pass
        if hasattr(self, 'vp'):
            try:
                self.vp.stop()
            except Exception:
                pass

        # ensure output directory
        if not hasattr(self, 'outputdir') or not self.outputdir:
            self.outputdir = os.path.join(os.getcwd(), 'recordings')
        os.makedirs(self.outputdir, exist_ok=True)

        timestamp = int(time.time())

        # --- Write metadata CSV (stimulus-level info) ---
        meta_file = os.path.join(self.outputdir, f"metadata_{timestamp}.csv")
        try:
            with open(meta_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=['stimulus_index', 'name', 'attributes', 'response', 'responsetime']
                )
                writer.writeheader()
                for idx, stim in enumerate(self.alldata):
                    writer.writerow({
                        'stimulus_index': idx,
                        'name': stim.get('name', ''),
                        'attributes': ";".join(stim.get('attributes', [])) if stim.get('attributes') else '',
                        'response': stim.get('response', ''),
                        'responsetime': stim.get('responsetime', '')
                    })
            logging.info("Metadata saved to %s", meta_file)
        except Exception as e:
            logging.error("Failed to save metadata: %s", e)

        # --- Prepare EEG: normalize all samples and collect keys ---
        eeg_entries = getattr(self, 'eeg_data', []) or []
        normalized_list = []  # list of tuples (entry, norm_dict_or_None, raw_str_or_None)
        seen_keys = []  # preserve order of first-seen keys
        count_dict = 0
        count_raw = 0

        for ent in eeg_entries:
            sample = ent.get('sample', None)
            norm, raw = self.normalize_sample(sample)
            normalized_list.append((ent, norm, raw))
            if norm:
                count_dict += 1
                for k in norm.keys():
                    if k not in seen_keys:
                        seen_keys.append(k)
            else:
                count_raw += 1

        logging.info("EEG samples: total=%d dict-like=%d raw=%d", len(eeg_entries), count_dict, count_raw)

        if not normalized_list:
            logging.info("No EEG data to save.")
            try:
                self.close()
            except Exception:
                pass
            return

        # sanitize seen_keys to safe column names
        safe_map = {}
        safe_keys = []
        for k in seen_keys:
            safe = re.sub(r'[^0-9a-zA-Z_]', '_', str(k))
            base = safe
            i = 1
            while safe in safe_keys:
                safe = f"{base}_{i}"
                i += 1
            safe_keys.append(safe)
            safe_map[k] = safe

        # build CSV header
        fieldnames = ['stimulus_index', 'time'] + safe_keys
        if count_raw > 0 and 'raw_sample' not in fieldnames:
            fieldnames.append('raw_sample')

        eeg_file = os.path.join(self.outputdir, f"eeg_{timestamp}.csv")
        try:
            with open(eeg_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for ent, norm, raw in normalized_list:
                    row = {
                        'stimulus_index': ent.get('stimulus_index', -1),
                        'time': ent.get('time', '')
                    }
                    if norm:
                        # fill channel columns
                        for orig_k, safe_k in safe_map.items():
                            v = norm.get(orig_k, '')
                            if isinstance(v, (list, tuple)):
                                v = ";".join(map(str, v))
                            row[safe_k] = v
                        if 'raw_sample' in fieldnames:
                            row['raw_sample'] = ''
                    else:
                        # no dict view => channel columns empty, put raw into raw_sample
                        for safe_k in safe_keys:
                            row[safe_k] = ''
                        row['raw_sample'] = raw if raw is not None else ''
                    # prune to fieldnames to avoid csv.DictWriter ValueError
                    pruned = {k: row.get(k, '') for k in fieldnames}
                    writer.writerow(pruned)
        except Exception as e:
            logging.exception("Failed to save EEG data: %s", e)

        # best-effort close cortex/session
        try:
            client = getattr(self, 'client', None) or getattr(self, 'cortex', None)
            if client is not None:
                for m in ('update_session', 'close_session', 'close', 'disconnect'):
                    if hasattr(client, m):
                        try:
                            getattr(client, m)()
                        except Exception:
                            logging.debug("Client.%s() raised", m, exc_info=True)
            logging.info("Cortex resources closed (best-effort).")
        except Exception:
            logging.debug("Error while closing Cortex resources", exc_info=True)

        try:
            self.close()
        except Exception:
            pass


