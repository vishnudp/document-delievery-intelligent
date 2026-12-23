"""Gets OCR ready: `python -m app.ocr_setup` in the backend folder, after `pip install -r requirements-ocr.txt`.

Downloads the models of the languages in OCR_LANGUAGES (about 8 MB each, checked against their checksum) and tries each one. This is the only
moment when OCR uses the network. For a server without internet, run it elsewhere and copy the folder OCR_MODELS_DIR.
"""
from __future__ import annotations

import sys
from pathlib import Path

from app.config import settings
from app.domain import ocr


def main() -> int:
    if not ocr.installed():
        print("The packages are not installed. Run: pip install -r requirements-ocr.txt")
        return 1
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    folder = Path(settings.ocr_models_dir)
    folder.mkdir(parents=True, exist_ok=True)
    bad = 0
    sample = Image.new("RGB", (500, 120), "white")
    ImageDraw.Draw(sample).text((40, 35), "Version 2019", fill="black", font=ImageFont.load_default(size=44))
    for code in ocr.wanted(settings.ocr_languages):
        name, lang, file = ocr.LANGUAGES[code]
        try:
            if file and not (folder / file).is_file():
                print(f"{name}: downloading the model")
                # the engine fetches a model when it reads for the first time
                RapidOCR(params={"Global.log_level": "error", "Global.use_cls": False, "Global.model_root_dir": str(folder), "Rec.lang_type": LangRec(lang),
                                 "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE})(np.asarray(sample))
            lines = ocr.read_page(sample, [code], str(folder), 2)["lines"]
            if "Version" not in " ".join(x["text"] for x in lines):
                raise RuntimeError("the model is there, but did not read the test picture")
            print(f"{name}: ready")
        except Exception as e:
            bad += 1
            print(f"{name}: not ready. {type(e).__name__}: {e}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
