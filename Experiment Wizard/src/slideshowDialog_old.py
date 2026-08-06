# -*- coding: utf-8 -*-
"""
Experiment Wizard - Slideshow Dialog
Patched for Python 3.13 + PyQt5

Original author: Jeroen Kools, 2011
Updated by ChatGPT, 2025
"""

import os
import time
import random
import datetime
import threading
import logging
import csv

from PyQt5 import QtCore, QtGui, QtWidgets, QtMultimedia, QtMultimediaWidgets

from fourier import doFFT
from gui import slideshowUi
from settings import Settings
from cortex import CortexClient


class VideoPlayer(QtWidgets.QWidget):
    """
    Replacement for Phonon.VideoPlayer using QMediaPlayer + QVideoWidget
    """
    finished = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super(VideoPlayer, self).__init__(parent)
        self.parent = parent

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.outputdir = os.path.join(os.getcwd(), "recordings", timestamp)
        os.makedirs(self.outputdir, exist_ok=True)
        logging.info(f"Output directory set to: {self.outputdir}")

        self.event_log_path = os.path.join(self.outputdir, "stimuli_log.csv")
        with open(self.event_log_path, "w") as f:
            f.write("timestamp,stimulus_path\n")

        # Initialize EEG storage immediately
        self.eeg_data = []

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
    # file type helpers (used by entityAdder file dialog filter)
    movietypes = "*.mp4 *.avi *.mov *.mkv"
    audiotypes = "*.mp3 *.wav *.ogg"

    def __init__(self, parent=None, settings=None, record_time=-1, app=None):
        super(slideshow, self).__init__(parent)

        # Setup UI (pass parent to setupUi)
        # NOTE: your slideshowUi.setupUi should accept parent (self)
        try:
            self.setupUi(self)
        except TypeError:
            # fallback: if slideshowUi.setupUi expects no args (older style), call it
            self.setupUi()

        self.parent = parent
        self.settings = settings
        self.record_time = record_time
        self.app = app

        # Experiment state
        self.images = []  # list of dicts {'path':..., 'name':..., 'attributes':...}
        self.atImage = 0
        self.response = 'None'
        self.responsetime = 0
        self.displaytime = time.perf_counter()
        self.alldata = []

        # Timers
        self.timer = QtCore.QTimer(self)
        self.countdownTimer = QtCore.QTimer(self)
        self.movieSegmentTimer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_image)

        # Video player (already present)
        self.vp = VideoPlayer(self)
        self.vp.finished.connect(self.on_video_finished)

        # Resolution
        self.resolution = QtWidgets.QDesktopWidget().availableGeometry()

        self.outputdir = os.path.join(os.getcwd(), "recordings")
        if not os.path.exists(self.outputdir):
            os.makedirs(self.outputdir)
        logging.info("Slideshow output directory: %s", self.outputdir)

        if not self.test_cortex_connection():
            logging.warning("Cortex test failed. EEG data will not be recorded.")

        # Initialize EEG storage immediately
        self.eeg_data = []

        # Populate images from settings (skip missing)
        if self.settings:
            for stim in getattr(self.settings, 'stimuli', []):
                path = str(getattr(stim, 'name', ''))
                attrs = getattr(stim, 'attributes', [])
                if os.path.exists(path):
                    self.images.append({'path': path, 'name': path, 'attributes': attrs})
                else:
                    logging.warning("Slideshow: missing stimulus file, skipping: %s", path)

        logging.info("Slideshow initialized. Valid images: %d", len(self.images))

        # Start slideshow if we have any images
        if len(self.images) == 0:
            logging.warning("No valid images to show.")
            self.disp.setText("No stimuli found.")
        else:
            # Determine interval: prefer settings.millisPerImg if present (ms), else use UI durationSpinbox
            interval_ms = None
            if self.settings and hasattr(self.settings, 'millisPerImg'):
                interval_ms = int(self.settings.millisPerImg)
            elif self.parent and hasattr(self.parent.ui, 'durationSpinbox'):
                interval_ms = int(self.parent.ui.durationSpinbox.value() * 1000)
            else:
                interval_ms = 1000 * 2  # default 2 seconds
            logging.info("Starting slideshow with interval %d ms", interval_ms)

            # optional countdown
            try:
                countdown_seconds = int(getattr(self.settings, 'countdownFrom', 0))
                if countdown_seconds > 0:
                    self.countdown(countdown_seconds)
            except Exception:
                pass

            # show first image and start timer
            self.atImage = 0
            self.update_image()        # show immediate first image
            self.timer.start(interval_ms)

    def test_cortex_connection(self):
        """Test whether Cortex is reachable and a headset is connected."""
        logging.info("Testing Cortex connection...")

        try:
            self.cortex.open()
            logging.info("Cortex API opened successfully.")

            # Check available headsets
            headsets = self.cortex.query_headsets()
            if not headsets:
                logging.warning("No headsets detected. Make sure your headset is powered on and paired.")
                return False
            logging.info("Headset(s) found: %s", headsets)

            # Subscribe to 'pow' (bandpower) stream
            self.cortex.sub_request(['pow'])
            logging.info("Subscribed to 'pow' stream.")

            # Try to get one sample with timeout
            data = self.cortex.get_data(timeout=2.0)
            if data is None:
                logging.warning("No EEG data received. Is your headset streaming?")
                return False

            logging.info("Test EEG sample received: %s", data)
            return True

        except Exception as e:
            logging.error("Cortex connection test failed: %s", e)
            return False

    def update_image(self):
        """Show next stimulus image, record metadata, and mark EEG association."""
        if self.atImage >= len(self.images):
            logging.info("Slideshow: reached end of images. Closing.")
            self.quitApp()
            return

        image = self.images[self.atImage]
        filepath = image['path']
        logging.debug("Slideshow: showing %s (index %d/%d)", filepath, self.atImage, len(self.images))

        # Display the stimulus
        if filepath.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')):
            pixmap = QtGui.QPixmap(filepath)
            if pixmap.isNull():
                logging.error("QPixmap failed to load image (isNull): %s", filepath)
                self.disp.setText("Failed to load image:\n" + os.path.basename(filepath))
            else:
                scaled = pixmap.scaled(self.resolution.size(), QtCore.Qt.KeepAspectRatio)
                self.disp.setPixmap(scaled)
                self.displaytime = time.perf_counter()
        elif filepath.lower().endswith(('.mp4', '.avi', '.mov', '.mkv')):
            logging.debug("Slideshow: sending file to VideoPlayer: %s", filepath)
            self.vp.play(filepath)
        else:
            logging.warning("Unsupported file type for slideshow: %s", filepath)
            self.disp.setText("Unsupported file:\n" + os.path.basename(filepath))

        # Record metadata for this stimulus
        stimdata = {
            "channels": {},  # to be filled when Cortex delivers data
            "attributes": image.get('attributes', []),
            "response": self.response,
            "responsetime": self.responsetime,
            "name": image.get('name', filepath),
        }
        self.alldata.append(stimdata)

        # Mark EEG samples as belonging to this stimulus and log them
        for s in self.eeg_data:
            if 'stimulus_index' not in s:
                s['stimulus_index'] = self.atImage
                logging.debug("EEG sample assigned to stimulus %d: %s", self.atImage, s['sample'])

        self.atImage += 1

    def cortex_listener_loop(self):
        """Continuously collect EEG samples from Cortex and append to self.eeg_data."""
        self.eeg_data = []  # initialize list to hold EEG samples

        try:
            self.cortex.open()
            logging.info("Cortex connection opened successfully.")

            # Request a 'pow' stream for bandpower data
            self.cortex.sub_request(['pow'])  # subscribe to band power
            logging.info("Subscribed to Cortex 'pow' stream.")

            while True:
                # Pull next sample (blocking with small timeout to avoid CPU hog)
                data = self.cortex.get_data(timeout=0.1)
                if data is None:
                    continue

                # Each 'data' is expected to be a dict with band power per channel
                # Example: {'time': timestamp, 'sample': {'AF3_alpha': 0.12, ...}}
                timestamp = time.time()
                if 'pow' in data:
                    sample = data['pow']
                    self.eeg_data.append({
                        'time': timestamp,
                        'sample': sample,
                        # stimulus_index will be filled automatically in update_image()
                    })

        except Exception as e:
            logging.error("[Cortex Listener Error] %s", e)

    def countdown(self, seconds=3):
        """Display countdown before experiment begins."""
        for i in range(seconds, 0, -1):
            self.disp.setText(str(i))
            QtWidgets.QApplication.processEvents()
            time.sleep(1)
        self.disp.setText("")

    def on_video_finished(self):
        """Triggered when video ends."""
        print("[Slideshow] Video finished")
        self.update_image()

    def processMovieSegment(self):
        """Record a movie segment and prepare next."""
        print("Movie segment", self.movieSegment)
        # placeholder: fill with Cortex bandpower extraction
        stimdata = {
            "channels": {},
            "attributes": self.images[self.atImage - 1].attributes,
            "response": self.response,
            "responsetime": self.responsetime,
            "name": f"{self.images[self.atImage - 1].name} segment {self.movieSegment}",
        }
        self.alldata.append(stimdata)
        self.movieSegment += 1
        self.response = 'None'
        self.responsetime = 0
        self.displaytime = time.perf_counter()

    def quitApp(self):
        """Stop timers, video, and write metadata + EEG to CSV."""
        # Stop timers and video
        for attr in ['timer', 'countdownTimer', 'movieSegmentTimer']:
            t = getattr(self, attr, None)
            if t:
                t.stop()
        if hasattr(self, 'vp'):
            self.vp.stop()

        # Ensure output directory exists
        if not hasattr(self, 'outputdir'):
            self.outputdir = os.path.join(os.getcwd(), 'recordings')
        os.makedirs(self.outputdir, exist_ok=True)

        timestamp = int(time.time())

        # Write metadata CSV
        meta_file = os.path.join(self.outputdir, f"metadata_{timestamp}.csv")
        try:
            with open(meta_file, 'w', newline='') as f:
                writer = csv.DictWriter(f,
                                        fieldnames=['stimulus_index', 'name', 'attributes', 'response', 'responsetime'])
                writer.writeheader()
                for idx, stim in enumerate(self.alldata):
                    writer.writerow({
                        'stimulus_index': idx,
                        'name': stim['name'],
                        'attributes': ";".join(stim.get('attributes', [])),
                        'response': stim['response'],
                        'responsetime': stim['responsetime']
                    })
            logging.info("Metadata saved to %s", meta_file)
        except Exception as e:
            logging.error("Failed to save metadata: %s", e)

        # Write EEG CSV
        if self.eeg_data:
            eeg_file = os.path.join(self.outputdir, f"eeg_{timestamp}.csv")
            try:
                # assume sample is a dict of channel:value
                fieldnames = ['stimulus_index', 'time'] + list(self.eeg_data[0]['sample'].keys())
                with open(eeg_file, 'w', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for s in self.eeg_data:
                        row = {'stimulus_index': s.get('stimulus_index', -1), 'time': s['time']}
                        row.update(s['sample'])
                        writer.writerow(row)
                        logging.debug("EEG sample written: %s", row)
                logging.info("EEG data saved to %s", eeg_file)
            except Exception as e:
                logging.error("Failed to save EEG data: %s", e)

        self.close()