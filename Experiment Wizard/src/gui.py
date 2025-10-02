# -*- coding: utf-8 -*-
##---------------------------#
#                            #
#    Experiment Wizard       #
#    GUI classes (PyQt5)     #
#                            #
#    Updated 2025            #
#                            #
##---------------------------#

import textwrap
from PyQt5 import QtCore, QtGui, QtWidgets, QtMultimedia, QtMultimediaWidgets

from PyQt5.QtWidgets import (
    QWidget, QPushButton, QListWidget, QCheckBox, QSpinBox,
    QComboBox, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox
)
from PyQt5.QtCore import Qt

import logging


# ---------------- Attribute Editor ---------------- #

class attributeEditorUi(object):
    def setupUi(self, editAttributeDialog):
        editAttributeDialog.setObjectName("editAttributeDialog")
        editAttributeDialog.resize(303, 175)

        self.buttonBox = QtWidgets.QDialogButtonBox(editAttributeDialog)
        self.buttonBox.setGeometry(QtCore.QRect(60, 140, 171, 32))
        self.buttonBox.setOrientation(QtCore.Qt.Horizontal)
        self.buttonBox.setStandardButtons(QtWidgets.QDialogButtonBox.Cancel | QtWidgets.QDialogButtonBox.Ok)

        self.label = QtWidgets.QLabel("Attribute name\n(e.g. Color)", editAttributeDialog)
        self.label.setGeometry(QtCore.QRect(10, 7, 81, 30))

        self.attributeName = QtWidgets.QLineEdit(editAttributeDialog)
        self.attributeName.setGeometry(QtCore.QRect(130, 10, 161, 20))

        self.attributesText = QtWidgets.QTextEdit(editAttributeDialog)
        self.attributesText.setGeometry(QtCore.QRect(130, 40, 161, 91))
        self.attributesText.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        self.label_2 = QtWidgets.QLabel(editAttributeDialog)
        self.label_2.setGeometry(QtCore.QRect(10, 38, 111, 91))
        self.label_2.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.label_2.setWordWrap(True)
        self.label_2.setText(
            "List the possible values for this attribute.\n"
            "Separate values by commas or semicolons (e.g. red, blue, green)"
        )

        # new-style signals
        self.buttonBox.accepted.connect(editAttributeDialog.accept)
        self.buttonBox.rejected.connect(editAttributeDialog.reject)


class experimentWizardUi(object):
    def setupUi(self, MainWindow):
        MainWindow.setWindowTitle("Experiment Wizard")
        self.centralWidget = QWidget(MainWindow)
        MainWindow.setCentralWidget(self.centralWidget)

        # ------------------ Subject Attributes ------------------
        self.subjAttAddButton = QPushButton("Add Attribute")
        self.subjAttRemoveButton = QPushButton("Remove Attribute")
        self.subjAttList = QListWidget()

        subjAttLayout = QVBoxLayout()
        subjAttLayout.addWidget(QLabel("Subject Attributes"))
        subjAttLayout.addWidget(self.subjAttList)
        subjAttBtnLayout = QHBoxLayout()
        subjAttBtnLayout.addWidget(self.subjAttAddButton)
        subjAttBtnLayout.addWidget(self.subjAttRemoveButton)
        subjAttLayout.addLayout(subjAttBtnLayout)
        subjAttGroup = QGroupBox("Subject Attributes")
        subjAttGroup.setLayout(subjAttLayout)

        # ------------------ Stimulus Attributes ------------------
        self.stimAttAddButton = QPushButton("Add Attribute")
        self.stimAttRemoveButton = QPushButton("Remove Attribute")
        self.stimAttList = QListWidget()

        stimAttLayout = QVBoxLayout()
        stimAttLayout.addWidget(QLabel("Stimulus Attributes"))
        stimAttLayout.addWidget(self.stimAttList)
        stimAttBtnLayout = QHBoxLayout()
        stimAttBtnLayout.addWidget(self.stimAttAddButton)
        stimAttBtnLayout.addWidget(self.stimAttRemoveButton)
        stimAttLayout.addLayout(stimAttBtnLayout)
        stimAttGroup = QGroupBox("Stimulus Attributes")
        stimAttGroup.setLayout(stimAttLayout)

        # ------------------ Subject Entities ------------------
        self.subjAddButton = QPushButton("Add Subject")
        self.subjRemoveButton = QPushButton("Remove Subject")
        self.subjectList = QListWidget()

        subjEntityLayout = QVBoxLayout()
        subjEntityLayout.addWidget(QLabel("Subjects"))
        subjEntityLayout.addWidget(self.subjectList)
        subjEntityBtnLayout = QHBoxLayout()
        subjEntityBtnLayout.addWidget(self.subjAddButton)
        subjEntityBtnLayout.addWidget(self.subjRemoveButton)
        subjEntityLayout.addLayout(subjEntityBtnLayout)
        subjEntityGroup = QGroupBox("Subjects")
        subjEntityGroup.setLayout(subjEntityLayout)

        # ------------------ Stimulus Entities ------------------
        self.stimAddButton = QPushButton("Add Stimulus")
        self.stimRemoveButton = QPushButton("Remove Stimulus")
        self.stimUpButton = QPushButton("Move Up")
        self.stimDownButton = QPushButton("Move Down")
        self.stimulusList = QListWidget()

        stimEntityLayout = QVBoxLayout()
        stimEntityLayout.addWidget(QLabel("Stimuli"))
        stimEntityLayout.addWidget(self.stimulusList)
        stimEntityBtnLayout1 = QHBoxLayout()
        stimEntityBtnLayout1.addWidget(self.stimAddButton)
        stimEntityBtnLayout1.addWidget(self.stimRemoveButton)
        stimEntityBtnLayout2 = QHBoxLayout()
        stimEntityBtnLayout2.addWidget(self.stimUpButton)
        stimEntityBtnLayout2.addWidget(self.stimDownButton)
        stimEntityLayout.addLayout(stimEntityBtnLayout1)
        stimEntityLayout.addLayout(stimEntityBtnLayout2)
        stimEntityGroup = QGroupBox("Stimuli")
        stimEntityGroup.setLayout(stimEntityLayout)

        # ------------------ Experiment Controls ------------------
        self.recordButton = QPushButton("Record")
        self.saveButton = QPushButton("Save")
        self.loadButton = QPushButton("Load")
        self.exitButton = QPushButton("Exit")

        self.randomizeCheckBox = QCheckBox("Randomize Order")
        self.lastUntilSpaceCheckBox = QCheckBox("Last until space")
        self.recordKeysCheckBox = QCheckBox("Record Keys")

        self.durationSpinbox = QSpinBox()
        self.durationSpinbox.setRange(0, 3600)
        self.durationSpinbox.setSuffix(" sec")
        self.intervalSpinbox = QSpinBox()
        self.intervalSpinbox.setRange(0, 3600)
        self.intervalSpinbox.setSuffix(" sec")

        self.backgroundColorComboBox = QComboBox()
        self.backgroundColorComboBox.addItems(["Grey", "Black", "White"])

        controlsLayout = QGridLayout()
        controlsLayout.addWidget(QLabel("Duration:"), 0, 0)
        controlsLayout.addWidget(self.durationSpinbox, 0, 1)
        controlsLayout.addWidget(QLabel("Interval:"), 1, 0)
        controlsLayout.addWidget(self.intervalSpinbox, 1, 1)
        controlsLayout.addWidget(QLabel("Background:"), 2, 0)
        controlsLayout.addWidget(self.backgroundColorComboBox, 2, 1)
        controlsLayout.addWidget(self.randomizeCheckBox, 3, 0)
        controlsLayout.addWidget(self.lastUntilSpaceCheckBox, 3, 1)
        controlsLayout.addWidget(self.recordKeysCheckBox, 4, 0, 1, 2)
        controlsLayout.addWidget(self.recordButton, 5, 0)
        controlsLayout.addWidget(self.saveButton, 5, 1)
        controlsLayout.addWidget(self.loadButton, 6, 0)
        controlsLayout.addWidget(self.exitButton, 6, 1)
        controlsGroup = QGroupBox("Experiment Controls")
        controlsGroup.setLayout(controlsLayout)

        # ------------------ Main Layout ------------------
        mainLayout = QGridLayout()
        mainLayout.addWidget(subjAttGroup, 0, 0)
        mainLayout.addWidget(stimAttGroup, 0, 1)
        mainLayout.addWidget(subjEntityGroup, 1, 0)
        mainLayout.addWidget(stimEntityGroup, 1, 1)
        mainLayout.addWidget(controlsGroup, 2, 0, 1, 2)

        self.centralWidget.setLayout(mainLayout)

class entityAdderUi(object):
    def setupUi(self, dialog):
        dialog.setObjectName("entityAdderDialog")
        dialog.resize(450, 250)
        dialog.setWindowTitle("Add Entity")

        # Main layout
        self.verticalLayout = QtWidgets.QVBoxLayout(dialog)

        # Label (used only for stimulus)
        self.label = QtWidgets.QLabel("Select stimulus file:", dialog)
        self.verticalLayout.addWidget(self.label)

        # Form layout
        self.formLayout = QtWidgets.QFormLayout()
        self.formLayout.setHorizontalSpacing(120)
        self.formLayout.setVerticalSpacing(10)
        self.formLayout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.verticalLayout.addLayout(self.formLayout)

        # Line edit (used for subject name input)
        self.lineEdit = QtWidgets.QLineEdit(dialog)
        self.formLayout.addRow("Name:", self.lineEdit)

        # Open file button (used for stimulus file selection)
        self.openButton = QtWidgets.QPushButton("Browse...", dialog)
        self.formLayout.addRow("File:", self.openButton)

        # Button box (OK / Cancel)
        self.buttonBox = QtWidgets.QDialogButtonBox(dialog)
        self.buttonBox.setOrientation(QtCore.Qt.Horizontal)
        self.buttonBox.setStandardButtons(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        self.verticalLayout.addWidget(self.buttonBox)

        # Connect signals
        self.buttonBox.accepted.connect(dialog.accept)
        self.buttonBox.rejected.connect(dialog.reject)

# ---------------- Slideshow + Video Player ---------------- #
class slideshowUi(object):
    def __init__(self, stimuli=None, stimulus_duration=2000, interval_duration=0, background_color="Grey",
                 parent=None):
        """
        Lightweight slideshow UI initializer.
        Creates a single fullscreen QLabel used for showing stimuli and blank intervals.

        This function intentionally creates both `self.disp` (used by slideshow.update_image)
        and `self.label` (older/alternative name) as aliases to the same QLabel so either
        name works in other code paths.
        """
        # basic attrs (safe defaults)
        self.parent = parent
        self.stimuli = stimuli or []
        self.stimulus_duration = int(stimulus_duration or 2000)
        self.interval_duration = int(interval_duration or 0)

        # background color -> QColor instance and css-friendly name
        bg_colors = {
            "Grey": QtGui.QColor("grey"),
            "Black": QtGui.QColor("black"),
            "White": QtGui.QColor("white")
        }
        self._bg_qcolor = bg_colors.get(background_color, QtGui.QColor("grey"))
        self._bg_css = self._bg_qcolor.name()

        # Create the QLabel that will display images or a blank screen
        # Use the legacy name `disp` because update_image() expects it;
        # create `label` as an alias for compatibility.
        self.disp = QtWidgets.QLabel(parent)
        # alias for other code paths
        self.label = self.disp

        # Visuals (match earlier style)
        try:
            self.disp.setAlignment(QtCore.Qt.AlignCenter)
        except Exception:
            pass
        try:
            self.disp.setFont(QtGui.QFont('Arial', 60))
        except Exception:
            pass
        try:
            self.disp.setWordWrap(True)
        except Exception:
            pass
        try:
            # hide the cursor while showing stimuli
            self.disp.setCursor(QtCore.Qt.BlankCursor)
        except Exception:
            pass

        # Ensure parent has a layout to which we can add the label
        if parent is not None:
            # if parent has no layout, create a simple one
            if parent.layout() is None:
                try:
                    parent.setLayout(QtWidgets.QVBoxLayout())
                except Exception:
                    # fallback to grid layout if vbox fails for any reason
                    try:
                        parent.setLayout(QtWidgets.QGridLayout())
                    except Exception:
                        # last-resort: do not add to parent if it can't accept a layout
                        pass
            # add the label to the parent's layout if available
            if parent.layout() is not None:
                try:
                    # set background style on the label so blank intervals show color
                    self.disp.setStyleSheet(f"background-color: {self._bg_css};")
                    parent.layout().addWidget(self.disp)
                except Exception:
                    # swallow layout-addition errors; UI will still function if added manually elsewhere
                    pass
            # attempt to show fullscreen on the parent if it's a top-level widget
            try:
                parent.showFullScreen()
            except Exception:
                # not fatal if parent can't be fullscreened here
                pass
        else:
            # If no parent provided, ensure label has its own layout by making this object a widget
            # (rare case; kept for compatibility)
            try:
                self.disp.setStyleSheet(f"background-color: {self._bg_css};")
            except Exception:
                pass

        # Do NOT schedule/show stimuli here; leave control to the slideshow class
        # (the slideshow class already calls update_image() to begin presentation).

        # Debug/info (optional; safe to keep)
        try:
            # prefer logging if available
            logging.getLogger(__name__).debug("slideshowUi initialized. stimuli=%d bg=%s",
                                              len(self.stimuli), self._bg_css)
        except Exception:
            pass

    def _show_stimulus(self):
        if self.current_index >= len(self.stimuli):
            print("INFO: Slideshow: reached end of images. Closing.")
            self.parent.close()
            return

        image_path = self.stimuli[self.current_index]
        print(f"DEBUG: Slideshow: showing {image_path} (index {self.current_index}/{len(self.stimuli)})")

        pixmap = QtGui.QPixmap(image_path)
        self.label.setPixmap(pixmap.scaled(self.label.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

        # Schedule the blank interval after stimulus_duration
        QtCore.QTimer.singleShot(self.stimulus_duration, self._show_interval)

    def _show_interval(self):
        print(f"DEBUG: Showing blank interval for {self.interval_duration} ms")

        # Clear the label to show blank screen
        self.label.clear()
        self.label.setStyleSheet(f"background-color: {self.bg_color.name()};")

        # Schedule next stimulus after interval_duration
        self.current_index += 1
        QtCore.QTimer.singleShot(self.interval_duration, self._show_stimulus)


class VideoPlayer(QtMultimedia.QMediaPlayer):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent

        # video widget
        self.videoWidget = QtMultimediaWidgets.QVideoWidget()
        self.setVideoOutput(self.videoWidget)
        self.videoWidget.setFullScreen(True)

        # finish -> quit
        self.mediaStatusChanged.connect(self._statusChanged)

    def _statusChanged(self, status):
        if status == QtMultimedia.QMediaPlayer.EndOfMedia:
            self.quit()

    def quit(self):
        self.stop()
        self.videoWidget.hide()


# ---------------- About Dialog ---------------- #

class about(QtWidgets.QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(Icons().aboutIcon)
        self.setWindowTitle("About")

        about1 = "By Jeroen Kools 2010-2012"
        about2 = "\n\nSpecial thanks to Sennay Ghebreab, Dayan Garmaev, David de Bos and all ICC students."
        about3 = "\n\nExperiment Wizard is freeware, released under GPL 3."

        text = textwrap.fill(about1, 42) + textwrap.fill(about2, 42) + textwrap.fill(about3, 42)
        label = QtWidgets.QLabel(text, self)
        label.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        label.setWordWrap(True)
        label.setStyleSheet("QLabel{ padding:12px 4px; }")

        ok = QtWidgets.QPushButton("OK", self)
        ok.clicked.connect(self.close)


# ---------------- Icons ---------------- #

class Icons(object):
    def __init__(self, parent=None):
        self.brainSmall = self.makeIcon("icon_brain16.ico")
        self.brainMed = self.makeIcon("icon_brain32.ico")
        self.brainBig = self.makeIcon("icon_brain64.ico")

        self.openIcon = self.makeIcon("OpenIcon.png")
        self.newIcon = self.makeIcon("newfile.png")
        self.saveIcon = self.makeIcon("save_icon.gif")
        self.exitIcon = self.makeIcon("exit.png")

        self.emotivIcon = self.makeIcon("emotiv.png")
        self.tutorialIcon = self.makeIcon("tutorial.gif")
        self.statsIcon = self.makeIcon("stats.png")
        self.aboutIcon = self.makeIcon("question_mark.png")
        self.advancedIcon = self.makeIcon("advanced.png")
        self.preferencesIcon = self.makeIcon("preferences.gif")
        self.wrenchIcon = self.makeIcon("wrench.gif")

    def makeIcon(self, imagefile):
        icon = QtGui.QIcon()
        icon.addPixmap(QtGui.QPixmap("images/" + imagefile), QtGui.QIcon.Normal, QtGui.QIcon.Off)
        return icon
