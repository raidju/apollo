# -*- mode: python ; coding: utf-8 -*-
# Packages the new GUI (the old one is still apollo.spec).
#
# Build:   uv run pyinstaller apollo-gui.spec --distpath launch --noconfirm
# Output:  Windows  launch/ApolloPreview/ApolloPreview.exe  (keep the whole folder)
#          Mac      launch/ApolloPreview.app
#
# It builds a folder, not one big file, because a single file has to unpack
# itself every time it opens, which is slow.

import sys

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

NAME = "ApolloPreview"
ON_MAC = sys.platform == "darwin"

datas = [("src/apollo/ui/web", "apollo/ui/web")]   # the screens
datas += [("src/apollo/ui/icon", "apollo/ui/icon")]
datas += collect_data_files("imageio_ffmpeg")      # ffmpeg, for MP3 and video imports
datas += [("src/apollo/sample_song_files", "apollo/sample_song_files")]
datas += [("CREDITS.md", "."), ("licenses", "licenses")]
# Each library's own license. Ours is left out: it holds the builder's folder path.
datas += [d for d in copy_metadata("apollo", recursive=True) if not d[1].startswith("apollo-")]

a = Analysis(
    ["launcher_gui.py"],
    pathex=["src"],
    datas=datas,
    excludes=[
        # Song prep: too large to bundle. It runs from the project's own install.
        "torch", "torchaudio", "demucs", "basic_pitch", "onnxruntime",
        "tensorflow", "coremltools", "huggingface_hub", "yaml",
        # Installed for tests or the old GUI, not used here.
        "librosa", "scipy", "sklearn", "numba", "llvmlite", "mir_eval",
        "matplotlib", "tkinter", "pytest",
    ],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=NAME,
    console=False,   # no black terminal window
    upx=False,
    icon=None if ON_MAC else "src/apollo/ui/icon/apollo.ico",
)

folder = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)

if ON_MAC:
    app = BUNDLE(
        folder,
        name=f"{NAME}.app",
        icon="src/apollo/ui/icon/apollo.icns",
        bundle_identifier="org.raidju.apollo.preview",
        info_plist={
            "CFBundleDisplayName": "Apollo Preview",
            "NSHighResolutionCapable": True,
            # macOS refuses the microphone unless the app says why it needs it.
            "NSMicrophoneUsageDescription":
                "Apollo listens to your instrument to tune it and score your playing.",
        },
    )
