# Third-party notices

QuestCast's own code is under the [MIT License](LICENSE). This page lists the third-party software QuestCast uses. **None of it is copied into this repository's source code.** The packaged Windows app (`QuestCast-win64.zip`) redistributes the components below unmodified, and ships their license texts in its `licenses` folder. The full texts are also in [licenses/](licenses/).

## Shipped in the Windows app

| Component | License | Source | How QuestCast uses it |
|---|---|---|---|
| **scrcpy server** (Genymobile / Romain Vimont) | Apache-2.0 — [text](licenses/Apache-2.0-scrcpy.txt) | https://github.com/Genymobile/scrcpy | Runs unmodified on the headset for USB / wireless-adb capture. The PC app speaks its documented protocol with its own code. |
| **adb** (Android Debug Bridge, with AdbWinApi.dll and AdbWinUsbApi.dll) | Apache-2.0 — [text](licenses/Apache-2.0-scrcpy.txt) | https://android.googlesource.com/platform/packages/modules/adb/ | Talks to the headset. Comes from scrcpy's official Windows release. |
| **Qt 6 / PySide6 / Shiboken6** (The Qt Company) | LGPL-3.0 — [LGPL-3.0](licenses/LGPL-3.0.txt), [GPL-3.0](licenses/GPL-3.0.txt) | https://code.qt.io/cgit/pyside/pyside-setup.git, https://download.qt.io/official_releases/QtForPython/ | User interface. Shipped as separate, replaceable DLLs in `_internal\PySide6`. |
| **PyAV** | BSD-3-Clause | https://github.com/PyAV-Org/PyAV | Video decoding (Python bindings for FFmpeg). |
| **FFmpeg** (libavcodec, libavformat, libavutil, libswscale, libswresample, libavfilter, libavdevice) | LGPL-3.0-or-later (built with `--enable-version3`) — [LGPL-3.0](licenses/LGPL-3.0.txt), [GPL-3.0](licenses/GPL-3.0.txt) | https://ffmpeg.org/download.html. PyAV's build: https://github.com/PyAV-Org/pyav-ffmpeg | H.264/H.265 decoding. Shipped as separate DLLs from PyAV's binary package. |
| **x264** | GPL-2.0-or-later — [text](licenses/GPL-2.0.txt) | https://code.videolan.org/videolan/x264 | A separate DLL that PyAV's FFmpeg build links to. QuestCast never encodes video, so it isn't used. |
| **x265** | GPL-2.0-or-later — [text](licenses/GPL-2.0.txt) | https://bitbucket.org/multicoreware/x265_git | Same as x264: linked by the FFmpeg build, not used. |
| dav1d, libopus, libvpx, libwebp, SVT-AV1, libvmaf | BSD-style (BSD-2-Clause, BSD-3-Clause, BSD-3-Clause-Clear, BSD-2-Clause-Patent) | https://code.videolan.org/videolan/dav1d, https://opus-codec.org, https://chromium.googlesource.com/webm/libvpx, https://chromium.googlesource.com/webm/libwebp, https://gitlab.com/AOMediaCodec/SVT-AV1, https://github.com/Netflix/vmaf | Codec libraries bundled with PyAV's FFmpeg build. |
| libvpl | MIT | https://github.com/intel/libvpl | Same as above. |
| libiconv | LGPL-2.1-or-later — [text](licenses/LGPL-2.1.txt) | https://www.gnu.org/software/libiconv/ | Same as above. |
| zlib | Zlib | https://zlib.net | Same as above. |
| libgcc, libstdc++ (MinGW-w64 GCC runtime) | GPL-3.0 with the GCC Runtime Library Exception | https://gcc.gnu.org | Runtime of the FFmpeg DLLs. The exception allows distributing them with any program. |
| winpthreads (MinGW-w64) | MIT / BSD-style | https://www.mingw-w64.org | Same as above. |
| **NumPy** | BSD-3-Clause (with bundled BSD/MIT/Zlib-licensed parts) | https://github.com/numpy/numpy | Handling video frame data. |
| **moderngl**, **glcontext** | MIT | https://github.com/moderngl/moderngl, https://github.com/moderngl/glcontext | OpenGL rendering (lens correction shader). |
| **Python 3.11** runtime | PSF-2.0 | https://www.python.org | Runs the app inside `QuestCast.exe`. |
| **PyInstaller** bootloader | GPL-2.0 with the PyInstaller bootloader exception | https://github.com/pyinstaller/pyinstaller | Starts `QuestCast.exe`. The exception allows distributing the packaged app under any license. |

The license files that come with PyAV, NumPy, moderngl, glcontext, PyInstaller and Python are copied into the app's `licenses` folder when the app is built (see [build-pc.ps1](build-pc.ps1)).

### Source code for the (L)GPL components

The (L)GPL components above are shipped unmodified, exactly as published by their projects. Their source code is available at the links in the table. If you received QuestCast's Windows app and want the exact corresponding source code of any (L)GPL component in it, open an issue in this repository. We will provide it for at least three years after the release that contained it.

Under the LGPL you may replace the Qt and FFmpeg DLLs in `_internal\` with your own compatible builds.

## Headset app (APK)

The Android app uses only the Android SDK APIs and contains no third-party code.

## Development only (not distributed)

`devtools/fake_headset.py` uses Pillow (MIT-CMU), and `build-pc.ps1` uses PyInstaller (GPL-2.0 with bootloader exception). They aren't part of the app's source or the shipped app, except for PyInstaller's bootloader listed above.
