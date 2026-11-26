# -*- mode: python ; coding: utf-8 -*-
# Normalmente você roda o construir.bat, que chama:  python -m PyInstaller --noconfirm --clean app.spec
# Para incluir o ffmpeg no pacote, coloque ffmpeg.exe (e ffprobe.exe) numa pasta "ffmpeg" aqui ao lado.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("ffmpeg", "ffmpeg")] if os.path.isdir("ffmpeg") else []
datas += [("meuyt/recursos", "meuyt/recursos")]
hiddenimports = collect_submodules("yt_dlp")

try:  # resolvedor de desafios do YouTube (vem com yt-dlp[default])
    datas += collect_data_files("yt_dlp_ejs")
    hiddenimports += collect_submodules("yt_dlp_ejs")
except Exception:
    pass

a = Analysis(
    ["executar.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets",
              "PyQt6.Qt3DCore", "PyQt6.QtQuick3D", "pytest", "pytestqt"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MeuYT",
          console=False, icon="meuyt/recursos/icone.ico", debug=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MeuYT")
