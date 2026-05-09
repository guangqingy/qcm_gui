# QCM200 Real-time Monitor (Tkinter)

A small Tkinter GUI for QCM200 real-time frequency/resistance monitoring over serial.

## Features
- Real-time frequency and resistance monitoring
- Data logging to timestamped text files
- Live plotting with auto-scaling
- Snapshot viewer with independent axis control
- Consistent left-sidebar layout with top status

## Requirements
- Python 3.9+
- A QCM200 instrument connected via serial

Python packages:
- numpy
- matplotlib
- pyserial

## Setup
```bash
pip install -r requirements.txt
```

## Run
```bash
python qcm_gui.py
```

## Notes
- Use the "Connect Device" button to select the serial port.
- Data logging writes plain text files from the GUI.
