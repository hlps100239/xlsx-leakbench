# Acknowledgements and third-party software

XLSX-LeakBench is an independent, MIT-licensed project. We thank the open-source maintainers whose tools make this work and its independent evaluation possible.

- [Python](https://www.python.org/) and its standard library power the dependency-free core.
- [openpyxl](https://openpyxl.readthedocs.io/) and [lxml](https://lxml.de/) are optional developer dependencies used to generate or independently read test workbooks, not required by the runtime package.
- [Tesseract](https://github.com/tesseract-ocr/tesseract) provides the optional local OCR executable (Apache-2.0). [bubblewrap](https://github.com/containers/bubblewrap) and [libseccomp](https://github.com/seccomp/libseccomp) provide optional Linux isolation. These are installed separately and are not bundled in this project.
- [spaCy](https://github.com/explosion/spaCy) and its [MIT-licensed English model](https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0) support the optional English NER review. See [model license and attribution](NER_REVIEW.md); no model weights or upstream code are redistributed.
- The authors of [Presidio](https://github.com/data-privacy-stack/presidio), Latenspect, data-deidentification and the other tools identified in [COMPETITORS.md](../COMPETITORS.md) and [external-evidence](../external-evidence/) provided valuable reference implementations or comparison targets. Their code and models are not claimed as our own. A comparison is not an endorsement.

Separately obtained dependencies are governed by their upstream licenses. This repository does not modify or redistribute their implementations in the core package. If third-party source is incorporated in the future, the original copyright and applicable license/NOTICE will be preserved alongside the relevant source, and changes will be documented.

Development is AI-assisted; see [development provenance](PROVENANCE.md) for the owner-directed process and retained evidence.
