# QuestCast

QuestCast shows a Meta Quest 3, 3S, 2 or Pro view on a Windows PC, over Wi-Fi or a USB cable. The PC app and the headset app are both available in English and Russian.

| Part | What it is | Where |
|---|---|---|
| **PC app** | A Windows app with a UI: a headset list, the live view with lens correction, recording, screenshots and fullscreen | [questcast/](questcast/) |
| **Headset app** | An Android app for Quest: it shows a 4-digit code, captures the view and streams it over Wi-Fi | [headset-app/](headset-app/) |

End-user instructions ship inside the zip: [Read me first.txt](assets/Read%20me%20first.txt) and [Прочти меня.txt](assets/Прочти%20меня.txt).

## Connection modes

| Mode | Needs | How it works |
|---|---|---|
| **A. Wi-Fi + headset app** | The QuestCast app installed and open in the headset | The PC finds the headset with a UDP broadcast on port 50555 and logs in with the 4-digit code over TCP port 50556. The app captures through Android MediaProjection and encodes with the headset's hardware H.264/H.265 encoder. |
| **B. USB cable** | Developer Mode and USB debugging | The PC pushes scrcpy's capture server over adb and streams through an adb tunnel. No app needed. |
| **C. Wi-Fi without the app** | B first, then "Go wireless" | The same as B, but over `adb tcpip`. It lasts until the headset reboots. |

The PC side decodes with FFmpeg (PyAV) and renders with an OpenGL shader that converts YUV to RGB and removes the lens distortion. The Quest panel holds both eyes side by side, pre-distorted for the lenses. The shader inverts a fisheye/rectilinear blend model (see [lens.py](questcast/lens.py)), which makes straight lines straight again. It also undoes a per-eye **roll**: each eye's image is drawn rotated on the panel, mirrored between the eyes. On Quest 3 this is 22°, measured from real panel frames with the rule that a point seen by both eyes must sit at the same height in both views. Other models default to 0°; adjust with Settings → "Eye rotation". Only the part of the panel the view actually needs is streamed.

## Status

- **Tested on a real Quest 3:**
  - USB mode at 60 fps.
  - Wi-Fi without the app at 60 fps with H.265.
  - Recording.
  - Lens correction.
- **Tested with [devtools/fake_headset.py](devtools/fake_headset.py) only:**
  - Wi-Fi with the headset app, which uses the same protocol as the real app: discovery, codes, stereo and flat detection, reconnect.
  - **Not yet tested on a real headset.** During testing the headset couldn't reach Meta's servers, and Horizon OS blocks every app launch in that state.
- Meta officially supports MediaProjection for casting apps ([docs](https://developers.meta.com/horizon/documentation/native/native-media-projection/)). The docs don't say whether the capture is the stereo panel or a flat view, so the PC app detects that from the picture.

## Building

You need Windows, Python 3.10+, and for the APK the Android SDK (build-tools and platform 34) plus JDK 17.

```powershell
.\setup.ps1                          # downloads scrcpy (server + adb), creates .venv
.\.venv\Scripts\python run_questcast.py   # run the PC app from source
.\headset-app\build.ps1              # -> headset-app\build\QuestCast.apk (no Gradle)
.\build-pc.ps1                       # -> dist\QuestCast-win64.zip and dist\QuestCast.apk
```

Dev tools:

```powershell
.\.venv\Scripts\python devtools\fake_headset.py --code 1234   # simulated headset app
.\.venv\Scripts\python devtools\check_translations.py          # every UI string has a Russian translation
```

## Layout

```
questcast/          PC app (PySide6 UI, PyAV decode, moderngl rendering)
  main_window.py    window, headset list, toolbar        dialogs.py  code entry, installer, settings
  session.py        one connection: source + worker      media.py    decode, record, reconnect
  wifi_source.py    discovery + headset-app protocol     scrcpy_source.py  USB/adb source
  video_widget.py   GPU shader view                      lens.py     lens model
  i18n.py           English/Russian text                 adb.py      adb helpers
headset-app/        Quest app (plain Java, built with SDK tools only)
devtools/           simulated headset, translation check
```

## License

QuestCast is released under the [MIT License](LICENSE).

The packaged Windows app also ships third-party components, each under its own license: the [scrcpy](https://github.com/Genymobile/scrcpy) server and adb (Apache-2.0), Qt/PySide6 (LGPL-3.0), and FFmpeg via PyAV (LGPL-3.0, plus GPL-2.0 x264/x265 libraries). [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) has the full list and source links. The license texts are in [licenses/](licenses/) and inside the zip.
