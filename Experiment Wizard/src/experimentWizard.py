
        #########################################
        #                                       #
        #           EXPERIMENT WIZARD           #
        #               Main file               #
        #            by Jeroen Kools            #
        #        jkools@science.uva.nl          #
        #              2010-2012                #
        #                                       #
        #########################################

import sys, os, getpass, re, subprocess, pickle, datetime, time
import winreg  # replaces _winreg in Python 3
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QApplication, QDialog, QComboBox, QDialogButtonBox,
    QFileDialog, QWidget, QTextEdit, QShortcut, QMainWindow
)
from PyQt5.QtGui import QKeySequence

import gui
from slideshowDialog import slideshow

import logging


class ExperimentWizard(QMainWindow):
    def __init__(self, app, parent=None):
        super().__init__(parent)

        self.version = '2.0-pyqt5'
        print(f"Starting Experiment Wizard {self.version}")
        self.parent = parent
        self.app = app
        self.statusbar = self.statusBar()
        self.statusbar.showMessage("Welcome!", 3500)

        # stats
        print("Loading statistics..")
        if os.path.exists('stats.cfg'):
            with open('stats.cfg', 'rb') as statsfile:
                self.stats = pickle.load(statsfile)
                self.stats.lastChecked = datetime.datetime.now()
        else:
            self.stats = stats(datetime.datetime.now())

        # ui setup
        print("Initializing user interface..")
        self.ui = gui.experimentWizardUi()
        self.ui.setupUi(self)
        print("Loading configuration..")
        self.settings = Settings(self)

        self.recordTime = -1
        self.deletedStim = -1
        self.deletedSubj = -1
        self.lastOpenFolder = ''
        self.lastSaveFolder = ''
        self.adderSettings = {}

        # ------------------ Connect Attribute Buttons ------------------
        # Subject Attributes
        self.ui.subjAttAddButton.clicked.connect(self.showAttributeEditor)
        self.ui.subjAttRemoveButton.clicked.connect(self.removeAttribute)
        # Stimulus Attributes
        self.ui.stimAttAddButton.clicked.connect(self.showAttributeEditor)
        self.ui.stimAttRemoveButton.clicked.connect(self.removeAttribute)

        # ------------------ Connect Entity Buttons ------------------
        # Subjects
        self.ui.subjAddButton.clicked.connect(self.showEntityAdder)
        self.ui.subjRemoveButton.clicked.connect(self.deleteSubject)
        # Stimuli
        self.ui.stimAddButton.clicked.connect(self.showEntityAdder)
        self.ui.stimRemoveButton.clicked.connect(self.deleteStimulus)

        # ------------------ Connect Experiment Control Buttons ------------------
        self.ui.recordButton.clicked.connect(self.runExperiment)
        self.ui.saveButton.clicked.connect(self.saveExperiment)
        self.ui.loadButton.clicked.connect(self.loadExperiment)
        self.ui.exitButton.clicked.connect(self.exit)

        # ------------------ Connect Stimulus List Navigation ------------------
        self.ui.stimDownButton.clicked.connect(self.stimDown)
        self.ui.stimUpButton.clicked.connect(self.stimUp)

        # Shortcut
        QShortcut(QKeySequence("Escape"), self, self.exit)


        # connect to eye tracker (stubbed)
        self.eyeTracker = None
        if self.settings.haveEyeTracker:
            try:
                print("Establishing connection to eye tracker..")
                self.settings.eyetracker = None  # TODO: implement eyetracker wrapper
            except Exception:
                self.settings.haveEyeTracker = False
                print("Can't establish connection to eye tracker!")

        print("Started successfully!")

    def reset(self):
        self.settings.reset(self)
        self.settings.show(self)
        self.refreshAttributes()
        self.refreshEntities()

    # Button methods
    def showAttributeEditor(self):
        # check source of signal: subject or stimulus attribute?
        sender = self.sender()
        if sender == self.ui.stimAddButton:
            self.attEditDialog = attributeEditor('stimulus', self)
        elif sender == self.ui.subjAttAddButton:
            self.attEditDialog = attributeEditor('subject', self)
        self.attEditDialog.show()

    # called after an attribute is added/removed
    # to update lists shown in ui
    def refreshAttributes(self):
        self.ui.subjAttList.clear()
        self.ui.stimAttList.clear()

        for name, vals in self.settings.subjectAttributes:
            if name:
                self.ui.subjAttList.addItem(name)
                for val in vals:
                    s = f"  * {val}"
                    if s.strip():
                        self.ui.subjAttList.addItem(s)

        for name, vals in self.settings.stimulusAttributes:
            if name:
                self.ui.stimAttList.addItem(name)
                for val in vals:
                    s = f"  * {val}"
                    if s.strip():
                        self.ui.stimAttList.addItem(s)

    def removeAttribute(self):
        sender = self.sender()

        if sender == self.ui.stimRemoveButton:
            selection = self.ui.stimAttList.selectedItems()[0].text().replace("  * ", "")
            for name, vals in self.settings.stimulusAttributes:
                if name == selection:
                    self.settings.stimulusAttributes.remove((name, vals))
                if selection in vals:
                    vals.remove(selection)

        if sender == self.ui.subjAttRemoveButton:
            selection = self.ui.subjAttList.selectedItems()[0].text().replace("  * ", "")
            for name, vals in self.settings.subjectAttributes:
                if name == selection:
                    self.settings.subjectAttributes.remove((name, vals))
                if selection in vals:
                    vals.remove(selection)

        self.refreshAttributes()
        self.refreshEntities()

    def showEntityAdder(self):
        sender = self.sender()
        if sender == self.ui.subjAttAddButton:
            self.entityAdder = entityAdder('subject', self)
        elif sender == self.ui.stimAddButton:
            self.entityAdder = entityAdder('stimulus', self)
        self.entityAdder.show()

    # updates the list widgets with subjects and stimuli after insertions/deletions
    def refreshEntities(self):
        self.ui.stimulusList.clear()
        self.ui.subjectList.clear()
        self.invalidSubjects = False
        self.invalidStimuli = False

        for i, subject in enumerate(self.settings.subjects):
            self.ui.subjectList.addItem(subject.name)
            if len(subject.getAttributes()) != len(self.settings.subjectAttributes):
                self.ui.subjectList.item(i).setBackground(QBrush(QColor("red")))
                self.ui.subjectList.item(i).setToolTip(
                    "This subject's attributes don't match the currently defined subject attributes!"
                )
                self.invalidSubjects = True

        for i, stimulus in enumerate(self.settings.stimuli):
            displayname = os.path.basename(str(stimulus.name))
            self.ui.stimulusList.addItem(displayname)
            if len(stimulus.getAttributes()) != len(self.settings.stimulusAttributes):
                self.ui.stimulusList.item(i).setBackground(QBrush(QColor("red")))
                self.ui.stimulusList.item(i).setToolTip(
                    "This stimulus' attributes don't match the currently defined stimulus attributes!"
                )
                self.invalidStimuli = True

        if self.deletedStim != -1:
            self.ui.stimulusList.setCurrentRow(self.deletedStim)
            self.deletedStim = -1

        if self.deletedSubj != -1:
            self.ui.subjectList.setCurrentRow(self.deletedSubj)
            self.deletedSubj = -1

    def deleteSubject(self):
        sender = self.sender()
        try:
            if sender == self.ui.subjDeleteButton:
                selectionItem = self.ui.subjectList.selectedItems()[0]
                selection = selectionItem.text()
                index = min(len(self.settings.subjects) - 2, self.ui.subjectList.row(selectionItem))
                self.deletedSubj = index
                self.settings.subjects = [s for s in self.settings.subjects if s.name != selection]
                self.statusbar.showMessage("Subject deleted", 2000)
                self.refreshEntities()

            if sender == self.ui.stimRemoveButton:
                selectionItem = self.ui.stimulusList.selectedItems()[0]
                selection = selectionItem.text()
                index = min(len(self.settings.stimuli) - 2, self.ui.stimulusList.row(selectionItem))
                self.deletedStim = index
                self.settings.stimuli = [
                    s for s in self.settings.stimuli if os.path.basename(s.name) != selection
                ]
                self.statusbar.showMessage("Stimulus deleted", 2000)
                self.refreshEntities()

        except Exception as e:
            print("Error deleting entity:", e)

    def deleteStimulus(self):
        sender = self.sender()
        try:
            if sender == self.ui.stimRemoveButton:
                selectionItem = self.ui.stimulusList.selectedItems()[0]
                selection = selectionItem.text()
                index = min(len(self.settings.stimuli) - 2, self.ui.stimulusList.row(selectionItem))
                self.deletedStim = index
                self.settings.stimuli = [
                    s for s in self.settings.stimuli if os.path.basename(s.name) != selection
                ]
                self.statusbar.showMessage("Stimulus deleted", 2000)
                self.refreshEntities()
        except Exception as e:
            print("Error deleting stimulus:", e)

    def stimDown(self):
        try:
            selectionItem = self.ui.stimulusList.selectedItems()[0]
            currentIndex = self.ui.stimulusList.row(selectionItem)
            targetIndex = min(len(self.settings.stimuli) - 1, currentIndex + 1)
            entity = self.settings.stimuli[currentIndex]

            self.ui.stimulusList.takeItem(currentIndex)
            self.settings.stimuli.pop(currentIndex)

            if targetIndex == self.ui.stimulusList.count():
                self.settings.stimuli.append(entity)
                self.ui.stimulusList.addItem(selectionItem)
            else:
                self.ui.stimulusList.insertItem(targetIndex, selectionItem)
                self.settings.stimuli.insert(targetIndex, entity)

            self.ui.stimulusList.setCurrentItem(selectionItem)

        except Exception as e:
            print("Can't move selection down!\n", e)

    def stimUp(self):
        try:
            selectionItem = self.ui.stimulusList.selectedItems()[0]
            currentIndex = self.ui.stimulusList.row(selectionItem)
            targetIndex = max(0, currentIndex - 1)
            entity = self.settings.stimuli[currentIndex]

            self.ui.stimulusList.takeItem(currentIndex)
            self.settings.stimuli.pop(currentIndex)

            self.settings.stimuli.insert(targetIndex, entity)
            self.ui.stimulusList.insertItem(targetIndex, selectionItem)
            self.ui.stimulusList.setCurrentItem(selectionItem)

        except Exception as e:
            print("Can't move selection up!\n", e)

    def exit(self):
        try:
            del self.slide.vp  # prevents crash on exit
        except Exception:
            pass
        self.stats.save()
        QApplication.closeAllWindows()
        QApplication.exit()
        QApplication.quit()

    # --- saving and loading ---
    def saveExperiment(self):
        user = getpass.getuser()
        folder = os.path.expanduser(f'~{user}/Desktop')
        if self.lastSaveFolder:
            folder = self.lastSaveFolder

        filename, _ = QFileDialog.getSaveFileName(
            self, "Save Experiment", folder, "Experiment (*.exp)"
        )
        if not filename:
            return

        if os.path.exists(filename):
            os.remove(filename)

        try:
            with open(filename, 'w', encoding='utf-8') as out:
                out.write(f'version={self.version}\n')
                out.write(f'randomizeOrder={self.ui.randomizeCheckBox.isChecked()}\n')
                out.write(f'spaceToContinue={self.ui.lastUntilSpaceCheckBox.isChecked()}\n')
                out.write(f'backgroundColor={self.ui.backgroundColorComboBox.currentIndex()}\n')
                out.write(f'stimulusDuration={self.ui.durationSpinbox.value()}\n')
                out.write(f'interStimulusInterval={self.ui.intervalSpinbox.value()}\n')
                out.write(f'recordKeys={self.ui.recordKeysCheckBox.isChecked()}\n')

                # write attributes
                for name, vals in self.settings.subjectAttributes:
                    out.write(f'subjAttr={name}:' + ",".join(vals) + "\n")
                for name, vals in self.settings.stimulusAttributes:
                    out.write(f'stimAttr={name}:' + ",".join(vals) + "\n")

                # write subjects and stimuli
                for subj in self.settings.subjects:
                    out.write(f'subject={subj.name}:' + ",".join(subj.getAttributes()) + "\n")
                for stim in self.settings.stimuli:
                    out.write(f'stimulus={stim.name}:' + ",".join(stim.getAttributes()) + "\n")

            self.lastSaveFolder = os.path.dirname(filename)
            self.statusbar.showMessage(f"Experiment saved: {filename}", 3000)

        except Exception as e:
            self.statusbar.showMessage(f"Failed to save experiment: {e}", 5000)
            print("Error saving experiment:", e)

    def loadExperiment(self):
        user = getpass.getuser()
        folder = os.path.expanduser(f'~{user}/Desktop')
        if self.lastOpenFolder:
            folder = self.lastOpenFolder

        filename, _ = QFileDialog.getOpenFileName(
            self, "Load Experiment", folder, "Experiment (*.exp)"
        )
        if not filename:
            return

        try:
            with open(filename, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            # reset current experiment
            self.settings.reset(self)
            for line in lines:
                line = line.strip()
                if not line or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key == 'version':
                    continue
                elif key == 'randomizeOrder':
                    self.ui.randomizeCheckBox.setChecked(val.lower() == 'true')
                elif key == 'spaceToContinue':
                    self.ui.lastUntilSpaceCheckBox.setChecked(val.lower() == 'true')
                elif key == 'backgroundColor':
                    self.ui.backgroundColorComboBox.setCurrentIndex(int(val))
                elif key == 'stimulusDuration':
                    self.ui.durationSpinbox.setValue(float(val))
                elif key == 'interStimulusInterval':
                    self.ui.intervalSpinbox.setValue(float(val))
                elif key == 'recordKeys':
                    self.ui.recordKeysCheckBox.setChecked(val.lower() == 'true')
                elif key.startswith('subjAttr'):
                    name, attrs = val.split(":", 1)
                    self.settings.subjectAttributes.append((name, attrs.split(",")))
                elif key.startswith('stimAttr'):
                    name, attrs = val.split(":", 1)
                    self.settings.stimulusAttributes.append((name, attrs.split(",")))
                elif key.startswith('subject'):
                    name, attrs = val.split(":", 1)
                    subj = Subject(name)
                    subj.setAttributes(attrs.split(","))
                    self.settings.subjects.append(subj)
                elif key.startswith('stimulus'):
                    name, attrs = val.split(":", 1)
                    stim = Stimulus(name)
                    stim.setAttributes(attrs.split(","))
                    self.settings.stimuli.append(stim)

            self.lastOpenFolder = os.path.dirname(filename)
            self.refreshAttributes()
            self.refreshEntities()
            self.statusbar.showMessage(f"Experiment loaded: {filename}", 3000)

        except Exception as e:
            self.statusbar.showMessage(f"Failed to load experiment: {e}", 5000)
            print("Error loading experiment:", e)

    def runExperiment(self):
        import os as _os
        import logging

        # If no stimuli are listed, prompt for duration recording (existing logic)
        if len(self.settings.stimuli) == 0 and self.recordTime == -1:
            self.prompt = RecordTimeDialog(self)
            self.prompt.show()
            return

        self.statusbar.showMessage("Starting experiment...", 3000)
        self.settings.hasRunExperiment = True
        self.settings.update(self)

        # Choose subject (keeps your previous logic)
        subj = entity('Anonymous', 'subject')
        if (len(self.settings.subjects) > 0) or (len(self.ui.subjectList.selectedItems()) > 0):
            if len(self.ui.subjectList.selectedItems()) > 0:
                selectedItem = self.ui.subjectList.selectedItems()[0]
                i = self.ui.subjectList.row(selectedItem)
                subj = self.settings.subjects[i]
            elif len(self.settings.subjects) == 1:
                subj = self.settings.subjects[0]

        # --- Debug: log stimuli and check file existence ---
        logging.info("Preparing slideshow. Stimulus count: %d", len(self.settings.stimuli))
        bad_paths = []
        for s in self.settings.stimuli:
            # make sure we use the module name that cannot be shadowed
            path = str(getattr(s, 'name', ''))
            exists = _os.path.exists(path)
            logging.debug("Stimulus: name=%r path=%r exists=%s attributes=%r",
                          getattr(s, 'name', None), path, exists, getattr(s, 'attributes', None))
            if not exists:
                bad_paths.append(path)

        if bad_paths:
            logging.warning("The following stimulus paths do not exist (they will be skipped):")
            for p in bad_paths:
                logging.warning("  %s", p)
            self.statusbar.showMessage("Some stimulus files not found. See log.", 5000)
            # continue anyway; slideshow will skip missing files

        # Create slideshow dialog, pass parent and settings
        try:
            # note: slideshow signature should accept parent=self, settings=self.settings, record_time=self.recordTime, app=self.app
            self.slide = slideshow(parent=self, settings=self.settings, record_time=self.recordTime, app=self.app)
            self.slide.show()
            self.slide.setFocus()
            self.stats.experimentsRun += 1
            self.stats.stimuliDisplayed += len(self.settings.stimuli)
        except Exception as e:
            logging.exception("Failed to start slideshow")
            self.statusbar.showMessage(f"Failed to start experiment: {e}", 5000)


        from PyQt5.QtWidgets import (
    QApplication, QDialog, QWidget, QComboBox, QTextEdit, QFileDialog,
    QDialogButtonBox
)
from PyQt5.QtCore import Qt
import gui  # assuming your UI files are in gui.py

# --- RecordTimeDialog ---
class RecordTimeDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.ui = gui.recordTimeUi()
        self.ui.setupUi(self)
        self.parent = parent

    def accept(self):
        self.parent.recordTime = self.ui.minuteSpinBox.value() * 60 + self.ui.secondsSpinBox.value()
        self.close()
        self.parent.runExperiment()

    def reject(self):
        self.parent.recordTime = 0
        self.close()


# --- SettingsDialog ---
class SettingsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.ui = gui.settingsUi()
        self.ui.setupUi(self)
        self.parent = parent

        # Load current settings in dialog
        self.ui.generateARFFCheckBox.setChecked(self.parent.settings.generateARFF)
        self.ui.generateCSVCheckBox.setChecked(self.parent.settings.generateCSV)
        self.ui.saveRawEEGCheckBox.setChecked(self.parent.settings.saveRawEEG)
        self.ui.comboBox.setCurrentIndex(self.ui.comboBox.findText(self.parent.settings.CSVseparator))
        self.ui.lineEdit_2.setText(self.parent.settings.outputPrefix)
        self.ui.lineEdit.setText(self.parent.settings.outputFolder)

        self.ui.comboBox_3.setCurrentIndex(self.ui.comboBox_3.findText(self.parent.settings.masking))
        self.ui.comboBox_2.setCurrentIndex(self.ui.comboBox_2.findText(self.parent.settings.masklength))
        self.ui.lineEdit_3.setText(self.parent.settings.maskfolder)
        self.ui.checkBox_4.setChecked(self.parent.settings.keysDuringMasks)
        self.ui.checkBox_5.setChecked(self.parent.settings.randomizeMasks)

        self.ui.spinBox.setValue(self.parent.settings.countdownFrom)
        self.ui.calibrateButton.setEnabled(self.parent.settings.haveEyeTracker)
        self.ui.eyetrackCheckBox.setChecked(self.parent.settings.enableEyeTracker)
        self.ui.eyetrackCheckBox.setEnabled(self.parent.settings.haveCalibrated)
        self.ui.wallTimeCheckBox.setChecked(self.parent.settings.wallTime)

    def accept(self):
        self.parent.statusBar().showMessage('Settings changed', 2000)

        self.parent.settings.generateARFF = self.ui.generateARFFCheckBox.isChecked()
        self.parent.settings.generateCSV = self.ui.generateCSVCheckBox.isChecked()
        self.parent.settings.saveRawEEG = self.ui.saveRawEEGCheckBox.isChecked()
        self.parent.settings.CSVseparator = self.ui.comboBox.currentText()
        self.parent.settings.outputPrefix = self.ui.lineEdit_2.text().strip()
        self.parent.settings.outputFolder = self.ui.lineEdit.text().strip()
        self.parent.settings.masking = self.ui.comboBox_3.currentText()
        self.parent.settings.masklength = self.ui.comboBox_2.currentText()
        self.parent.settings.maskfolder = self.ui.lineEdit_3.text()
        self.parent.settings.keysDuringMasks = self.ui.checkBox_4.isChecked()
        self.parent.settings.randomizeMasks = self.ui.checkBox_5.isChecked()
        self.parent.settings.countdownFrom = self.ui.spinBox.value()
        self.parent.settings.enableEyeTracker = self.ui.eyetrackCheckBox.isChecked()
        self.parent.settings.wallTime = self.ui.wallTimeCheckBox.isChecked()

        self.close()

    def setMaskFolder(self):
        user = getpass.getuser()
        folder1 = os.path.expanduser(f'~{user}/Desktop')
        if self.parent.lastOpenFolder:
            folder1 = self.parent.lastOpenFolder
        maskfolder = QFileDialog.getExistingDirectory(self, 'Select folder', folder1)
        if maskfolder:
            self.ui.lineEdit_3.setText(maskfolder)

    def setOutputFolder(self):
        user = getpass.getuser()
        folder1 = os.path.expanduser(f'~{user}/Desktop')
        if self.parent.lastOpenFolder:
            folder1 = self.parent.lastOpenFolder
        outputfolder = QFileDialog.getExistingDirectory(self, 'Select folder', folder1)
        if outputfolder:
            self.ui.lineEdit.setText(outputfolder)

    def calibrate(self):
        if self.parent.settings.haveEyeTracker:
            self.ui.eyetrackCheckBox.setEnabled(True)
            self.parent.settings.eyetracker.calibrate()
            self.parent.settings.haveCalibrated = True


# --- Settings ---
class Settings:
    def __init__(self, parent):
        self.subjectAttributes = []
        self.stimulusAttributes = []
        self.subjects = []
        self.stimuli = []

        self.CORTEX_CLIENT_ID = os.environ.get('CORTEX_CLIENT_ID', None)
        self.CORTEX_CLIENT_SECRET = os.environ.get('CORTEX_CLIENT_SECRET', None)

        self.hasRunExperiment = False
        self.recordKeys = True
        self.shuffle = False
        self.untilSpacePressed = False
        parent.ui.recordKeysCheckBox.setChecked(True)
        parent.ui.randomizeCheckBox.setChecked(False)
        parent.ui.lastUntilSpaceCheckBox.setChecked(False)
        self.millisPerImg = 5000
        self.millisMaskDuration = 1000
        self.bgColor = 'Grey'

        # output settings
        self.generateARFF = True
        self.generateCSV = True
        self.saveRawEEG = False
        self.CSVseparator = 'Semicolon'
        self.outputPrefix = ''
        self.outputFolder = ''

        # masking settings
        self.masking = 'None'
        self.masklength = 'Until <space>'
        self.maskfolder = ''
        self.keysDuringMasks = False
        self.randomizeMasks = False

        # misc settings
        self.countdownFrom = 3
        self.enableEyeTracker = False
        self.haveCalibrated = False
        # self.haveEyeTracker = parent.getKeys()['eyetracker']
        self.haveEyeTracker = False # temp set to False. Needs to be re-added in case eyetracker does get integrated.
        self.wallTime = False


    def reset(self, parent):
        ThaveCalibrated = self.haveCalibrated
        TenableEyetracker = self.enableEyeTracker
        self.__init__(parent)
        self.haveCalibrated = ThaveCalibrated
        self.enableEyeTracker = TenableEyetracker

    def update(self, parent):
        self.shuffle = parent.ui.randomizeCheckBox.isChecked()
        self.recordKeys = parent.ui.recordKeysCheckBox.isChecked()
        self.untilSpacePressed = parent.ui.lastUntilSpaceCheckBox.isChecked()
        self.millisPerImg = 1000 * parent.ui.durationSpinbox.value()
        if self.untilSpacePressed:
            self.millisPerImg = 600_000  # 10 minutes
        self.millisMaskDuration = 1000 * parent.ui.intervalSpinbox.value()
        self.bgColor = parent.ui.backgroundColorComboBox.currentText()

    def show(self, parent):
        parent.ui.randomizeCheckBox.setChecked(self.shuffle)
        parent.ui.recordKeysCheckBox.setChecked(self.recordKeys)
        parent.ui.lastUntilSpaceCheckBox.setChecked(self.untilSpacePressed)
        if not self.untilSpacePressed:
            parent.ui.durationSpinbox.setValue(self.millisPerImg / 1000)
        parent.ui.intervalSpinbox.setValue(self.millisMaskDuration / 1000)
        parent.ui.backgroundColorComboBox.setCurrentIndex(
            parent.ui.backgroundColorComboBox.findText(self.bgColor)
        )


# --- Stats ---
class stats:
    def __init__(self, lastChecked):
        self.experimentsRun = 0
        self.stimuliDisplayed = 0
        self.installDate = datetime.datetime.now()
        self.totalRunTime = datetime.timedelta(0)
        self.lastChecked = lastChecked

    def refresh(self):
        self.totalRunTime += datetime.datetime.now() - self.lastChecked
        self.lastChecked = datetime.datetime.now()

    def save(self):
        self.refresh()
        with open('stats.cfg', 'wb') as statsfile:
            pickle.dump(self, statsfile)


class statsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = gui.statsUi()
        self.ui.setupUi(self)
        self.setWindowTitle("Statistics")

        parent.stats.refresh()
        self.stats = parent.stats
        l1 = str(self.stats.experimentsRun)
        l2 = str(self.stats.stimuliDisplayed)
        l3 = self.stats.installDate.strftime('%b %d %Y %H:%M')
        l4 = self.stats.totalRunTime
        hours = l4.seconds // 3600
        minutes = (l4.seconds % 3600) // 60
        seconds = l4.seconds % 60
        m4 = f"{l4.days} days, {hours}:{minutes:02}:{seconds:02}"

        self.ui.label.setText(f"Experiments run: {l1}")
        self.ui.label_2.setText(f"Stimuli displayed: {l2}")
        self.ui.label_3.setText(f"Installed: {l3}")
        self.ui.label_4.setText(f"Total running time: {m4}")


# --- Attribute Editor ---
class attributeEditor(QDialog):
    def __init__(self, type, parent=None):
        super().__init__(parent)
        self.ui = gui.attributeEditorUi()
        self.ui.setupUi(self)
        self.ui.attributeName.setFocus()

        self.parent = parent
        self.type = type
        self.setWindowTitle(f"Add {type} attribute")

        self.ui.buttonBox.accepted.connect(self.submitAttr)
        self.ui.attributesText.textChanged.connect(self.changed)

    def changed(self):
        txt = self.ui.attributesText.toPlainText()
        if '\n' in txt or '\r' in txt:
            self.submitAttr()
            self.parent.refreshAttributes()
            self.close()

    def submitAttr(self):
        name = self.ui.attributeName.text().replace(' ', '_')
        values = [v.replace(' ', '_') for v in self.ui.attributesText.toPlainText().replace(',', ';').split(';')]
        if self.type == 'stimulus':
            self.parent.settings.stimulusAttributes.append((name, values))
        elif self.type == 'subject':
            self.parent.settings.subjectAttributes.append((name, values))
        self.parent.refreshEntities()
        self.parent.refreshAttributes()


# --- Entity Adder ---
class entityAdder(QDialog):
    def __init__(self, type, parent=None):
        super().__init__(parent)
        self.ui = gui.entityAdderUi()
        self.ui.setupUi(self)
        self.ui.buttonBox.setStandardButtons(QDialogButtonBox.Cancel)
        self.ui.formLayout.setHorizontalSpacing(120)
        self.ui.formLayout.setFieldGrowthPolicy(0)
        self.parent = parent
        self.type = type
        self.setWindowTitle(f"Add {type}")
        self.names = ['']

        if self.type == 'subject':
            self.attributes = parent.settings.subjectAttributes
            self.ui.openButton.hide()
            self.ui.lineEdit.returnPressed.connect(self.submitSubject)
            self.ui.lineEdit.returnPressed.connect(self.parent.refreshEntities)
        else:  # stimulus
            self.attributes = parent.settings.stimulusAttributes
            self.ui.label.hide()
            self.ui.openButton.clicked.connect(self.selectStimulus)

        for (name, vals) in self.attributes:
            combobox = QComboBox(self)
            combobox.addItems(vals)
            combobox.setMinimumContentsLength(9)
            if name in self.parent.adderSettings:
                i = combobox.findText(self.parent.adderSettings[name])
                combobox.setCurrentIndex(i)
            self.ui.formLayout.addRow(name, combobox)

        self.ui.lineEdit.textChanged.connect(self.enableOK)
        self.ui.buttonBox.accepted.connect(self.submitEntity)
        self.ui.buttonBox.accepted.connect(self.parent.refreshEntities)

    def selectStimulus(self):
        user = getpass.getuser()
        folder = os.path.expanduser(f'~{user}/Desktop')
        if self.parent.lastOpenFolder:
            folder = self.parent.lastOpenFolder

        types = f"Media files (*.png *.gif *.jpg *.bmp *.jpeg {slideshow.movietypes} {slideshow.audiotypes})"
        filenames, _ = QFileDialog.getOpenFileNames(self, 'Select file', folder, types)
        if filenames:
            self.parent.lastOpenFolder = os.path.dirname(filenames[0])
            self.names = filenames
            if len(filenames) == 1:
                self.ui.lineEdit.setText(filenames[0])
            else:
                self.ui.lineEdit.setText(f"{len(filenames)} files selected")

    def enableOK(self, text):
        if (os.path.exists(self.names[0]) if self.names else False) or self.type == 'subject':
            self.ui.buttonBox.setStandardButtons(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)

    def submitSubject(self):
        self.names = [self.ui.lineEdit.text()]
        self.submitEntity()
        self.close()

    def submitEntity(self):
        if self.names == [''] and self.type == 'subject':
            self.names = [self.ui.lineEdit.text()]
        for name in self.names:
            name = name.strip()
            e = entity(name, self.type)
            n = self.ui.formLayout.rowCount()
            for i in range(n):
                item = self.ui.formLayout.itemAt(i, 1).widget()
                label = self.ui.formLayout.itemAt(i, 0).widget().text()
                if isinstance(item, QComboBox):
                    e.addAttribute(label, item.currentText())
                    self.parent.adderSettings[label] = item.currentText()
                elif isinstance(item, QTextEdit):
                    e.addAttribute("Instruction", item.toPlainText())

            if self.type == 'stimulus':
                self.parent.settings.stimuli.append(e)
            else:
                self.parent.settings.subjects.append(e)

        if len(self.names) == 1:
            self.parent.statusBar().showMessage(f"{self.type.capitalize()} added!", 2000)
        else:
            self.parent.statusBar().showMessage(f"{len(self.names)} stimuli added!", 2000)


# --- Entity ---
class entity:
    def __init__(self, name, type):
        self.name = name
        self.type = type
        self.attributes = []
        self.data = ''

    def addAttribute(self, attr, val):
        self.attributes.append((attr, val))

    def getAttributes(self):
        return self.attributes

        
# main loop
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s %(levelname)s: %(message)s',
        handlers=[logging.FileHandler("experiment_wizard_debug.log", mode='w', encoding='utf-8'),
                  logging.StreamHandler()]
    )
    logging.info("Experiment Wizard start")


    app = QApplication(sys.argv)
    QApplication.setApplicationName("Experiment Wizard")
    myapp = ExperimentWizard(app)
    myapp.show()
    sys.exit(app.exec_())

