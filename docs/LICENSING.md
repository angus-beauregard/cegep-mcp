# Licensing and content ownership

Original project code is MIT licensed, copyright 2026 Angus Beauregard.
This license does not apply to teacher documents, messages, college content,
Omnivox software, or third-party dependencies. The project is unofficial and
is not affiliated with Skytech, Omnivox, or any college. No logos are bundled.

The owner reports IT permission to use their own account. This repository stays
private. Permission to access material is not permission to redistribute it.
Downloaded documents and raw portal captures remain in private local storage.
Only synthetic fixtures may be committed.

PDF extraction uses pypdf (BSD-3-Clause):
https://pypdf.readthedocs.io/en/5.9.0/meta/faq.html

Rendering uses pypdfium2 (Apache-2.0 / BSD-3-Clause) and PDFium. Binary
redistributions must retain PDFium's bundled dependency licenses:
https://pypdfium2-team.github.io/pypdfium2/readme.html#licensing

Installed wheels retain their license directories in container images. Do not
strip site-packages license metadata when minimizing the image. Generate a
fresh dependency license inventory for each release. Optional external programs
such as Tesseract or LibreOffice keep their own licenses.
