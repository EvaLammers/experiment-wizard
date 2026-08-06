import sys
import time
from PyQt4 import QtGui
from slideshowDialog_old import slideshow  # your modified class
from your_settings_module import Settings  # adjust import if settings.py is elsewhere
from your_subject_module import Subject  # adjust import for your subject class

# ----------------------------
# 1. Prepare dummy subject and settings
# ----------------------------
subject = Subject()
subject.name = "TestSubject"

settings = Settings()
settings.enableEyeTracker = False   # turn off for now
settings.recordKeys = False
settings.bgColor = "Black"
settings.millisPerImg = 1000        # 1 second per image
settings.millisMaskDuration = 500
settings.stimuli = [                   # minimal dummy stimuli
    type('Stimulus', (), {'name': 'image1.png', 'attributes': [('attr1', 0)]})(),
    type('Stimulus', (), {'name': 'image2.png', 'attributes': [('attr1', 1)]})()
]
settings.masking = 'None'
settings.outputFolder = './test_output'
settings.outputPrefix = 'Test_'
settings.shuffle = False
settings.CSVseparator = 'Semicolon'
settings.countdownFrom = 2
settings.saveRawEEG = False

recordTime = -1  # run full slideshow normally

# ----------------------------
# 2. Start PyQt application
# ----------------------------
app = QtGui.QApplication(sys.argv)
slide_show = slideshow(subject, settings, recordTime, app)

# ----------------------------
# 3. Run the slideshow for a few seconds then close
# ----------------------------
def stop_after_delay():
    print("Stopping test harness after 10 seconds...")
    slide_show.quitApp()
    app.quit()

QtCore.QTimer.singleShot(10000, stop_after_delay)  # run for 10 seconds

sys.exit(app.exec_())
