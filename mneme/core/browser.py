"""Um único lugar para decidir qual navegador abrir.

MNEME_BROWSER   msedge (padrão no Windows), chromium (padrão nos demais) ou chrome
MNEME_HEADLESS  1 ou 0 (padrão: com janela no Windows, sem janela nos demais)
"""
from __future__ import annotations

import os
import sys


def launch(playwright):
    windows = sys.platform == "win32"
    name = os.environ.get("MNEME_BROWSER", "msedge" if windows else "chromium").strip().lower()
    headless = os.environ.get("MNEME_HEADLESS", "0" if windows else "1").strip() == "1"
    options = {"headless": headless}
    if name != "chromium":  # o Chromium embutido do Playwright não usa canal
        options["channel"] = name
    return playwright.chromium.launch(**options)
