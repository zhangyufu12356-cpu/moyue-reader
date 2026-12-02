# Third-party notices

MoYue Reader bundles or depends on the following third-party components.

## LXGW WenKai (霞鹜文楷)

- Project: https://github.com/lxgw/LxgwWenKai
- Version bundled: 1.530 (Regular)
- License: SIL Open Font License, Version 1.1
- Full license text: `assets/fonts/OFL.txt` (also copied to `LICENSES/LXGW-WenKai-OFL.txt` in the release folder)
- The font is bundled unmodified.

## Qt for Python / PySide6 / Qt 6

- Project: https://www.qt.io/qt-for-python
- License: LGPLv3 (Qt and PySide6)
- Qt libraries are dynamically loaded from the application bundle. Qt/PySide6 source and license information are available from the project websites.
- License text: https://www.gnu.org/licenses/lgpl-3.0.html

## PyMuPDF / MuPDF

- Project: https://pymupdf.readthedocs.io/
- Version bundled: PyMuPDF 1.28.2
- License: dual licensed, GNU AGPL-3.0 or Artifex commercial license.
- This build uses the AGPL option. If you redistribute this application, comply with the AGPL
  (including providing corresponding source) or obtain a commercial PyMuPDF license.
- License text: `LICENSES/PyMuPDF-AGPL-3.0.txt` (also at https://www.gnu.org/licenses/agpl-3.0.html)

## RapidOCR / PaddleOCR models

- Project: https://github.com/RapidAI/RapidOCR
- Version bundled: RapidOCR 3.10.0
- License: Apache-2.0
- Bundled OCR models: PP-OCRv6 detection/classification/recognition models (PaddleOCR project, Apache-2.0)
- License text: `LICENSES/Apache-2.0.txt`
- The OCR engine runs fully offline; no images or text are uploaded.

## ONNX Runtime

- Project: https://onnxruntime.ai/
- Version bundled: 1.32.0
- License: MIT
- License text: `LICENSES/ONNX-Runtime-MIT.txt`

## OpenCV

- Project: https://opencv.org/
- License: Apache-2.0
- Used only by the bundled OCR engine for image preprocessing; no camera or network access.
- License text: `LICENSES/Apache-2.0.txt`

## PyInstaller

- Project: https://pyinstaller.org/
- License: GPL-2.0-or-later with a special exception for distributing bundled applications.
- License text: https://pyinstaller.org/en/stable/license.html

## Lucide icons

- Project: https://lucide.dev/
- License: ISC
- Some icon shapes in this project are inspired by / adapted from Lucide's outline icon set.

ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT).
All other copyright (c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any purpose with or
without fee is hereby granted, provided that the above copyright notice and this permission
notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS
SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL
THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY
DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF
CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE
OR PERFORMANCE OF THIS SOFTWARE.

## Sample novel

《山海夜行》 is an original short novel written for this project and is included for
demonstration purposes only.
