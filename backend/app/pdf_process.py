"""Run untrusted PDF parsing apart from the ingestion worker."""

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .pdf import PAGE_TEXT_LIMIT, UnsafeDocument, cfg


def parse_pdf(data: bytes) -> list[tuple[int, str]]:
    if len(data) > cfg.max_upload_mb * 1024 * 1024:
        raise UnsafeDocument("The PDF exceeds the configured size limit")
    environment = {
        key: os.environ[key]
        for key in ("PATH", "HF_HOME", "TESSDATA_PREFIX", "DOCLING_ARTIFACTS_PATH")
        if key in os.environ
    }
    environment.update(
        FIELDWORK_PDF_CHILD="1",
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        LC_ALL="C.UTF-8",
        HF_HUB_OFFLINE="1",
        OMP_NUM_THREADS=str(cfg.inference_threads),
        MKL_NUM_THREADS=str(cfg.inference_threads),
        INFERENCE_THREADS=str(cfg.inference_threads),
        MAX_UPLOAD_MB=str(cfg.max_upload_mb),
        MAX_PDF_PAGES=str(cfg.max_pdf_pages),
        PROCESSOR=cfg.processor,
        OCR_ENABLED=str(cfg.ocr_enabled),
        OCR_LANGUAGES=cfg.ocr_languages,
        OCR_MAX_PAGES=str(cfg.ocr_max_pages),
    )
    with tempfile.TemporaryDirectory(prefix="fieldwork-pdf-") as temporary:
        environment["HOME"] = environment["TMPDIR"] = temporary
        with (
            tempfile.TemporaryFile(dir=temporary) as output,
            subprocess.Popen(
                [sys.executable, "-m", "app.pdf_process", str(output.fileno())],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                pass_fds=(output.fileno(),),
                stderr=subprocess.DEVNULL,
                cwd=temporary,
                env=environment,
                start_new_session=True,
            ) as child,
        ):
            try:
                child.communicate(input=data, timeout=250)
            except BaseException:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                if isinstance(sys.exception(), subprocess.TimeoutExpired):
                    raise UnsafeDocument(
                        "PDF processing exceeded its time limit. Split the document."
                    ) from None
                raise
            if child.returncode:
                raise UnsafeDocument("The PDF parser exited before completing the document")
            output.seek(0)
            try:
                payload = json.load(output)
            except (UnicodeError, ValueError) as exc:
                raise UnsafeDocument("The PDF parser returned an invalid result") from exc
    if "error" in payload:
        raise UnsafeDocument(str(payload["error"])[:240])
    return [(number, text) for number, text in payload["pages"]]


def deny_network() -> None:
    import ctypes
    import errno

    seccomp = ctypes.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    seccomp.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
    seccomp.seccomp_release.argtypes = [ctypes.c_void_p]
    context = seccomp.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("Could not initialize the PDF parser syscall filter")
    try:
        reject = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO
        # No sockets are passed to the child. Disallow opening any, including through io_uring.
        for syscall in (b"socket", b"socketpair", b"io_uring_setup", b"io_uring_enter", b"io_uring_register"):
            number = seccomp.seccomp_syscall_resolve_name(syscall)
            if number >= 0 and seccomp.seccomp_rule_add(context, reject, number, 0) != 0:
                raise RuntimeError("Could not install a PDF parser syscall rule")
        if seccomp.seccomp_load(context) != 0:
            raise RuntimeError("Could not load the PDF parser syscall filter")
    finally:
        seccomp.seccomp_release(context)


def main():
    import resource

    from .pdf import extract_pages

    deny_network()
    memory = (4 if cfg.processor == "docling" else 1) * 1024**3
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (240, 240))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    output = cfg.max_pdf_pages * (PAGE_TEXT_LIMIT * 6 + 40) + 4096
    resource.setrlimit(resource.RLIMIT_FSIZE, (output, output))
    limit = cfg.max_upload_mb * 1024 * 1024
    with os.fdopen(int(sys.argv[1]), "w", encoding="utf-8") as result:
        try:
            pages = extract_pages(sys.stdin.buffer.read(limit + 1), "document.pdf")
        except UnsafeDocument as exc:
            json.dump({"error": str(exc)}, result, ensure_ascii=False)
        else:
            json.dump({"pages": pages}, result, ensure_ascii=False)


if __name__ == "__main__":
    main()
