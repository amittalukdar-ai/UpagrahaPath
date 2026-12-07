# UpagrahaPath

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24917843.svg)](https://doi.org/10.5281/zenodo.24917843)

Real-time satellite tracker and ground-station learning app in Assamese (অসমীয়া), English and Hindi (हिन्दी).

A Windows app for the UpagrahaPath Ground Station, Dibrugarh. It works in **Assamese, English and Hindi**, and it is made for **beginners**.

It tells you when satellites pass over your station, alerts you before each pass, **records Meteor weather pictures for you with SatDump**, explains every number it shows, and keeps a log of everything you receive. It is also a **learning app**: short chapters, hands-on experiments and quizzes teach how satellites, radio waves and weather pictures work.

Version 1.0.1.

---

## New in 0.3: learn, receive, pictures

| Part | What it does |
|---|---|
| **(i) beside every value** | Elevation, azimuth, distance, range rate, Doppler, NORAD ID, orbit age, gain, sample rate, bias tee and more. Hover for a one-line meaning; click for a simple explanation with an everyday comparison. Each explanation can be switched between অসমীয়া, English and हिन्दी inside the pop-up. Column titles with an (i) can be clicked too. |
| **Learn tab** | 9 chapters (plus "Start here", the beginner's guide): orbits, where to look, passes, radio waves, Doppler, orbit data (TLE), your radio, pictures from Meteor, reading the map. 37 explanations, 27 quiz questions, 15 "Did you know?" facts. Your progress and quiz stars are saved. |
| **Experiments** | Move a satellite higher and watch its speed and period change; point to any place in the sky and get "face north-east, look up 4 fists"; see how wavelength sets antenna size; play a pass and watch the Doppler shift; turn the gain knob on a pretend spectrum; decode a real TLE, colour by colour. |
| **Receive tab** | UpagrahaPath finds SatDump, checks your setup (checklist and a 20-second test), and records Meteor passes: one you choose, or every good pass automatically. It starts SatDump a minute before the satellite rises, shows the live signal (SNR) and lock, keeps Windows awake, and turns SatDump's error messages into plain advice. |
| **Pictures tab** | All recordings with thumbnails, a plain explanation of each picture (natural colour, MCIR, infrared channels...), a big viewer, and a "shareable picture" with a caption bar (saved in `Documents\UpagrahaPath\share`). You can also open folders you decoded with SatDump yourself. |
| **Automatic log** | After each recording a line is added to the observation log (number of pictures, best signal). |

### Receiving with SatDump: one-time setup

1. Install **SatDump 1.2.2** (free) from https://github.com/SatDump/SatDump/releases. If Windows says a DLL is missing, install Microsoft's free "Visual C++ Redistributable (x64)".
2. Plug in the RTL-SDR and install its **WinUSB driver with Zadig** (https://zadig.akeo.ie/): choose "Bulk-In, Interface (Interface 0)", WinUSB, Install.
3. Close SDR#, SDR++ or any other program that uses the dongle.
4. In UpagrahaPath's **Receive** tab press **Find SatDump** (or **Choose satdump.exe...**), tick the checklist, and press **Test my setup**.
5. Choose a pass and press **Record the selected pass**, or tick **Record good passes automatically**.

UpagrahaPath runs SatDump as a separate program with this command (you never need to type it):
`satdump live meteor_m2-x_lrpt <folder> --source rtlsdr --samplerate 1024000 --frequency 137900000 --gain 30 --timeout <seconds> --http_server 127.0.0.1:<port> --finish_processing`
(SatDump 2.x: UpagrahaPath adds the word `legacy` after `satdump` by itself.) Recordings go to `Documents\UpagrahaPath\passes`, one folder per pass, with a `upagrahapath_pass.json` describing it.

---

## Made for beginners

| Help | What it does |
|---|---|
| **Welcome setup** | On the first start, 5 simple steps: language, your location, orbit data, alerts, then an offer to take the tour. |
| **Guided tour** | The window darkens and a pop-up explains one part at a time (17 steps), with Next / Back. Start it again any time from **Help** (top right). |
| **Next good pass card** | At the top of Upcoming passes: the next good pass, a live countdown, and how high it goes, in plain words. |
| **"How do I receive this pass?"** | Step-by-step instructions for that exact pass: when, where to look, frequency, Doppler, and what to click in SatDump or SDR++. Different steps for weather satellites, the ISS and CubeSats. |
| **Tips on every page** | A yellow tip line explains each page. You can turn them off in Settings. |
| **Explanations on hover** | Hover over a table heading (Max elevation, Direction, Quality and so on) to see what it means. |
| **Beginner's guide** | Now "Start here", the first chapter of the Learn tab: what you need, your first weather image, what the words mean, and fixes for common problems. |
| **Click an alert** | Clicking a Windows notification opens the instructions for that pass. |

## What it shows

| Tab | What you get |
|---|---|
| **Upcoming passes** | Every pass of your tracked satellites for the next few days. Export to CSV. |
| **Sky view** | The selected pass drawn on a sky chart, live position, satellite details and frequencies (from SatNOGS). |
| **Map** | Where your satellites are right now (World / Asia / India), their path for the next 100 minutes, the area that can receive the selected satellite, and day/night. |
| **Above me now** | Every satellite above your station at this moment. Click **Count ALL active satellites** to see all of them, Starlink included (often 600–800 at a time). |
| **Doppler** | Doppler curve and table for the selected pass at any frequency. Export to CSV for lab work. |
| **Observation log** | Record each pass you tried (good / partial / nothing) with notes. Saved automatically as a CSV file. |
| **Guide** | The beginner's guide. |
| **Settings** | Station name and location (Northeast cities built in), minimum elevation, alerts, tips. |

- **Alerts:** Windows notifications 60 minutes and 10 minutes before each pass, and when it rises.
- **Works offline:** internet is only needed to update orbit data, about once a week. The app updates by itself when the data is more than 2 days old.

---

## Install and run

**First time:**

1. **Install Python 3.12** from https://www.python.org/downloads/
   - On the first installer screen, tick **"Add python.exe to PATH"**.
2. **Extract** the `UpagrahaPath` folder from the zip, for example to `Documents\UpagrahaPath`.
3. **Double-click `run.bat`.**
   - The first time, it installs the needed packages (internet, about 100 MB, 2–5 minutes).
   - After that, the app opens in a few seconds.
4. The welcome setup guides you through the rest.

**Updating from version 0.1:** extract the new zip **over your old `UpagrahaPath` folder** and say *Yes* to replace the files. Keep the `.venv` folder, so nothing needs downloading again. Your settings and log are kept.

**If nothing opens:** run `run.bat debug` from a Command Prompt in the folder. It shows the error message.

**Closing the window** keeps the app running in the system tray (near the clock) so alerts keep working. Right-click the tray icon and choose Quit to close it completely.

---

## Where your data is saved

| What | Where |
|---|---|
| Observation log | `Documents\UpagrahaPath\observation_log.csv` (opens in Excel, Assamese text included) |
| CSV exports | `Documents\UpagrahaPath\` (default) |
| Settings, orbit data, frequency cache | `%APPDATA%\UpagrahaPath\` |

---

## Make a .exe to share

1. Run `run.bat` once (so the packages are installed).
2. Double-click **`build_exe.bat`**.
3. Your app is in `dist\UpagrahaPath\UpagrahaPath.exe`.
4. To share it, zip the whole `dist\UpagrahaPath` folder, and include `THIRD_PARTY_LICENSES.txt`.

---

## Translations

All on-screen text is in the `translations` folder (`as.json`, `en.json`, `hi.json`). The beginner's guide pages are in the `guide` folder (`as.html`, `en.html`, `hi.html`). The lessons (explanations, chapters, quiz, facts) are in the `learn` folder (`as.json`, `en.json`, `hi.json`); in a quiz, the **first** answer listed is the right one (the app shuffles them).

To improve a translation, open the file in Notepad or VS Code, change the text, and save it as UTF-8. In the `.json` files, change only the text on the **right** side, and keep anything in `{curly brackets}` unchanged. Restart the app to see the changes.

**Please have a native Assamese speaker review `translations/as.json`, `learn/as.json` and `guide/as.html`, and a Hindi speaker the `hi` files, before you publish the app.**

---

## Project files

```
UpagrahaPath/
├── main.py                  start the app
├── run.bat / build_exe.bat  run, or build the .exe, on Windows
├── requirements.txt         Python packages
├── THIRD_PARTY_LICENSES.txt licences of the free software and data used
├── app/
│   ├── mainwindow.py        the window, tabs, alerts
│   ├── onboarding.py        welcome setup, guided tour, pass instructions
│   ├── learn.py             (i) buttons, explanation cards, Learn tab, quizzes
│   ├── explorers.py         the hands-on experiments in the Learn tab
│   ├── satdump.py           finding, testing and running SatDump
│   ├── receive.py           Receive tab (recording passes)
│   ├── gallery.py           Pictures tab and shareable pictures
│   ├── predict.py           pass prediction, live position, Doppler (SGP4 via Skyfield)
│   ├── fastsky.py           very fast positions for thousands of satellites
│   ├── mapview.py           world map, day/night, coverage circle
│   ├── tle.py               orbit data download (CelesTrak) and storage
│   ├── satellites.py        hand-picked satellites with frequencies
│   ├── widgets.py           sky chart and line chart
│   ├── fmt.py               friendly time and direction text
│   ├── i18n.py              language system
│   ├── config.py            settings and station locations
│   └── resources.py         file paths
├── translations/            en.json, as.json, hi.json
├── learn/                   lessons: en.json, as.json, hi.json
├── guide/                   beginner's guide pages
├── data/                    map (Natural Earth) and fallback orbit data
└── assets/                  app icon
```

---

## Copyright and licences

- The app's code was written for this project. It copies no code, text, icons or screen designs from other satellite apps (SatMe, Star Walk, Gpredict, Orbitron and others).
- It uses free open-source libraries and open data under their own licences; see `THIRD_PARTY_LICENSES.txt`. Keep that file with the app when you share it.
- SatDump (GPL-3) is not included in UpagrahaPath and none of its code is copied: UpagrahaPath only starts the satdump.exe that you installed, as a separate program.
- The map shows land and sea only, with no national borders.
- Before you publish or sell the app, choose a licence for your own code, and check that the name "UpagrahaPath" isn't already a registered trademark for software.

---

## Ideas for the next versions

- Live waterfall of the radio signal during a recording (planned "C1").
- Listen to the ISS voice (FM) with automatic Doppler tuning (planned "C2").
- ISS "visible by eye" passes for evening sky watching.
- Assamese digits option (১২:৩০).
- An installer (Inno Setup) and a Microsoft Store listing.
- Android version using the same prediction logic.


---

## Licence and citation

Code: MIT licence (see `LICENSE`). Third-party parts keep their own licences (see `THIRD_PARTY_LICENSES.txt`).
To cite this software, use `CITATION.cff` (GitHub shows a "Cite this repository" button) or:

Talukdar, A. (2026). *UpagrahaPath* (Version 1.0.1) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.24917843
