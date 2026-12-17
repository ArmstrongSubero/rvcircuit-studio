# RV Circuit Studio

A desktop IDE for CircuitPython. It runs natively on Windows, macOS and Linux, works fully offline, and is a modern replacement for Mu Editor.

<img width="1919" height="1028" alt="RV Circuit Studio" src="https://github.com/user-attachments/assets/bcb31219-b637-4829-98ca-18c95bcd0e5c" />

There are no accounts, no telemetry and no cloud. Your code stays on your machine, and the IDE can run from a flash drive, which makes it a good fit for classrooms and places where internet access is spotty or data privacy matters. All features are tested on hardware and verified across platforms. RV Circuit Studio is free and open source.

## New in 1.2

- Dabao (Baochip-1x) RISC-V support, with Save and Save Permanently
- ESP32-C3 RISC-V MCU support through Manual port mode, for boards that have no CIRCUITPY drive
- Library Manager installs over serial on boards without a drive
- Windows installer alongside the portable exe
- New startup screen and a tidier toolbar
- Text sizes now match across Windows, macOS and Linux
- Baochip-1x based Dabao has Replaced the RP2350 as the Recommended Board


Tested and Recommended Boards:
 - Baochip Dabao
 - ESP32-C3
 - Raspberry Pi PICO 2
 - RP2040 (Legacy)

## Baochip and the Dabao

RV Circuit Studio is the IDE for CircuitPython on the Dabao, the board built around the Baochip-1x. The Dabao does not behave like other CircuitPython boards, and the IDE is built around the difference.

<img width="720" alt="RV Circuit Studio running a program on the Dabao" src="docs/images/studio_dabao.png" />

### A drive that lives in RAM

On most boards the CIRCUITPY drive is flash, and every save wears it a little. The Baochip-1x stores data in RRAM, which is rated for about 10,000 write cycles. To protect it, CircuitPython on the Dabao keeps the whole CIRCUITPY drive in RAM. The chip's storage is only written when you ask for it.

Circuit Studio recognises a Baochip board as soon as it is plugged in and changes how saving works.

### Save and Run work in RAM

- Save writes your file to the RAM drive
- Run writes code.py to the RAM drive and restarts the program
- Neither touches the chip's storage, so you can save and run as often as you like
- A reset or a power cycle brings back whatever was last saved to the chip

This is the mode for writing and testing. Nothing you do here uses up the chip.

### Save Permanently writes the chip

A Save Permanently button appears in the toolbar while a Baochip board is connected. It is hidden for every other board.

- It saves the current tab, stops the running program, and has the board copy the RAM drive to the chip
- Only the pages that changed are written
- The status shows Saving to chip while it works, then Saved permanently
- The status bar reports how many pages were written, or that there was nothing to write
- If your program was running, it starts again when the save is done

Use it when the program is ready to keep. After that the board starts your program at every power on.

### Putting CircuitPython on the Dabao

The Dabao CircuitPython Installer is a separate app that puts CircuitPython on the board. It is in the Releases beside RV Circuit Studio.

<img width="520" alt="Dabao CircuitPython Installer" src="docs/images/dabao_installer.png" />

The installer follows the same idea as Save Permanently and offers two choices.

- Try CircuitPython runs it until the next reset and leaves the chip as it was
- Install Permanently writes it to the chip so it starts at every power on

### Tested on the Dabao

- Run and Stop
- Save, with the board reloading on its own
- Save Permanently
- The debugger, with breakpoints, stepping, watches and conditional breakpoints

These are covered by the hardware tests in this repo, which were run on a Dabao board.

## Features

### Visual Debugger

Step through code line by line with the executing line highlighted in the editor. The advanced view opens in its own window, where you can set conditional breakpoints, watch variables live and restart from the top.

<img width="720" alt="Debugger stopped at a breakpoint with watch values" src="docs/images/studio_debugger.png" />

### Serial Plotter

A live plotter that reads every CircuitPython print format: tuples, CSV, space separated and labelled values. Record a session with one click. XY mode draws phase plots, Lissajous figures and spirals.

<img width="720" alt="Plotter showing a reading and its average" src="docs/images/studio_plotter.png" />

### Data Analysis

Hit Record, capture sensor data, then open the Analysis view. You can zoom, pan, hover over points, show and hide traces from the legend, and see the minimum, maximum, average and standard deviation of each channel. Export to CSV, or load CSV files from the board for analysis later.

<img width="900" height="620" alt="Analysis view" src="https://github.com/user-attachments/assets/3bf9a26c-9753-435c-848d-f555d125916e" />

### Library Manager

The IDE reads the imports in your code and installs the libraries it needs with one click. You can also search and browse the Adafruit Bundle.

<img width="720" alt="Library Manager listing the libraries on the board" src="docs/images/studio_libraries.png" />

### Code Snippets

Ready to run examples covering GPIO, debounce, state machines, ADC and DAC, PWM, DSP filters, serial protocols and more. Each snippet opens as a complete sample in its own tab.

<img width="720" alt="Snippet opened in a new tab" src="docs/images/studio_snippets.png" />

### Auto Backup

Every time you press Run, your code is saved to the board and backed up to your computer. If the board gets corrupted or wiped, your code is still on your computer.

<img width="1016" height="637" alt="Auto backup" src="https://github.com/user-attachments/assets/13edb60e-f7f2-4da6-805a-18467776298e" />

### File Management

Manage the files on your board like a local drive. Create, edit and organise them without leaving the IDE.

<img width="361" height="286" alt="File management" src="https://github.com/user-attachments/assets/c93642c6-0f02-4e9f-8757-da6075ca5d77" />

### Font Scaling

Editor and interface font sizes are set separately. Set everything to 16 pt on a large monitor, or keep it compact on a laptop.

<img width="533" height="459" alt="Font settings" src="https://github.com/user-attachments/assets/b6fbd0cc-6730-49f0-9c0a-bc1d8165f2d8" />

### Camera View

Show your board and circuit while streaming, teaching remotely or working with others.

<img width="1913" height="94" alt="Camera view" src="https://github.com/user-attachments/assets/52085be0-9be0-45ee-83c4-aa5c6f250f06" />

### Manual Port for Boards Without a Drive

Some boards, such as the ESP32-C3, have no CIRCUITPY drive. Tick Manual, pick the serial port, and Run, Save, the debugger and the Library Manager all work over the serial connection.

## How It Compares

Mu Editor has been retired by its maintainers. Compared with Mu, browser based IDEs and VS Code with Tio, RV Circuit Studio is the one that has all of these in a single tool.



## How It Compares

| Feature                      | RV Circuit Studio | Mu     | Browser based IDEs | VS Code + Tio   |
| ---------------------------- | ----------------- | ------ | ------------------ | --------------- |
| Real-time streaming plotter  | Yes               | Broken | Batch only         | No              |
| Record and analyze data      | Yes               | No     | No                 | No              |
| XY / parametric plots        | Yes               | No     | Yes                | No              |
| Open CSV in analysis view    | Yes               | No     | No                 | No              |
| Visual line-by-line debugger | Yes               | No     | No                 | No              |
| One click library manager    | Yes               | No     | No                 | Manual (CircUp) |
| Auto-backup to host          | Yes               | No     | No                 | No              |
| Offline / native             | Yes               | Yes    | No                 | Yes             |
| Zero-install option          | .exe download     | pip    | Yes                | No              |
| Auto-start on connect        | Yes               | No     | N/A                | No              |
| Code snippets library        | Yes               | No     | No                 | Extensions      |

## Install

### Windows

Download the installer or the portable exe from [Releases](https://github.com/ArmstrongSubero/rvcircuit-studio/releases). The portable exe needs no install and no admin privileges.

Or with pip:

```
pip install rvcircuit-studio
rvcircuit-studio
```

### macOS

Download the .dmg from [Releases](https://github.com/ArmstrongSubero/rvcircuit-studio/releases).

Or with pip:

```
pip install rvcircuit-studio
```

If rvcircuit-studio isn't found after the install, add its bin folder to your PATH:

```
echo 'export PATH="$HOME/.pyenv/versions/3.12.3/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
rvcircuit-studio
```

### Linux

Download the standalone binary from [Releases](https://github.com/ArmstrongSubero/rvcircuit-studio/releases), then make it executable and run it:

```
chmod +x RVCircuitStudio-1.2.1-linux-x86_64
./RVCircuitStudio-1.2.1-linux-x86_64
```

You may need libxcb-cursor0, and to add yourself to the dialout group for serial port access:

```
sudo apt install libxcb-cursor0
sudo usermod -a -G dialout $USER
```

Log out and back in after the group change.

Or with pip:

```
pip install rvcircuit-studio
rvcircuit-studio
```

## Requirements

Python 3.10 or newer. Tested with the Pico, Pico 2, Dabao (Baochip-1x) and ESP32-C3. It should work with any CircuitPython board.

## Scope

CircuitPython's strength is that it works out of the box. Circuit Studio is built to keep that true on selected RISC-V hardware and the Raspberry Pi Pico, so it is deliberate about what ships as supported.

RV Circuit Studio is a curated CircuitPython environment. Everything the tooling manages is tested against tagged CircuitPython releases. A board is on the supported list because it has been brought up and verified here. Boards outside the list are not blocked. They are simply not managed.

The Library Manager shows the Adafruit Bundle only, because that bundle is built and tested against tagged CircuitPython releases on a known schedule. The Community Bundle contains good work, but it also contains libraries that are unmaintained or have not kept up with recent CircuitPython, and I cannot verify all of it. If something appears in the Library Manager, it should just work. Anything else still runs. Drop the .mpy file or the library folder into lib and Circuit Studio treats it like any other library. The curation applies to what the tool manages for you, and it places no limit on what you can use.

Requests to widen the supported set are welcome as information, but the answer is usually no. The project supports a few things well and verifies them on hardware, in the spirit of the early Arduino days.

## Contributing

Bug reports are welcome, so please open an issue if you find one. Because of the number of AI generated pull requests, I am not accepting pull requests. You can reach me at armstrongsubero@gmail.com, and I am very open to suggestions and improvements.

## AI Policy

Please do not post AI generated content in issues or discussions.

## License

Apache 2.0

## Author

Armstrong Subero, [rvembedded.com](https://rvembedded.com)
