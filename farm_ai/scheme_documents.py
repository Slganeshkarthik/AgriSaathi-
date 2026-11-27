"""Read farmer-supplied text evidence locally for one research request."""

from io import BytesIO
from pathlib import PurePath
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile
from zlib import error as DecompressionError

from pypdf import PdfReader, apply_configuration
from pypdf.errors import PyPdfError
from werkzeug.formparser import parse_form_data

from .client import AIError
from .government_schemes import GOALS, tokens


MAX_FILES = 3
MAX_FILE = 2 * 1024 * 1024
MAX_PAGES = 25
MAX_TEXT = 100_000
MAX_PASSAGES = 6
MAX_PDF_STREAM = 4 * 1024 * 1024
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PROFILE_TERMS = tokens("farmer farming agriculture owner tenant lease sharecrop landless land hectare acres patta "
                       "holding cultivation eligibility state district crop soil irrigation age income pension farmer ID "
                       "farmland Maharashtra Odisha Tamil Nadu कृषि किसान जमीन हेक्टेयर जमीन शेतकरी விவசாயி நிலம்")


def read_research_form(request):
    if request.mimetype != "multipart/form-data" or not request.mimetype_params.get("boundary"):
        raise AIError("Send the scheme profile and documents as a form.", 415, "form_required")
    try:
        _, profile, uploads = parse_form_data(
            request.environ, stream_factory=lambda **_options: BytesIO(),
            max_content_length=MAX_FILES * MAX_FILE + 64 * 1024,
            max_form_memory_size=128 * 1024, max_form_parts=12, silent=False,
        )
    except ValueError:
        raise AIError("The uploaded form could not be read.", 400, "invalid_form") from None
    files = [file for file in uploads.getlist("documents") if file.filename]
    if len(files) > MAX_FILES:
        raise AIError(f"Select up to {MAX_FILES} documents per search.", 400, "too_many_documents")
    return profile, files


def pdf_sections(data):
    if not data.startswith(b"%PDF-"):
        raise ValueError("This file does not appear to be a PDF.")
    try:
        with (apply_configuration(
                array_based_stream_maximum_output_length=MAX_PDF_STREAM,
                brotli_maximum_output_length=MAX_PDF_STREAM,
                jbig2_maximum_output_length=MAX_PDF_STREAM, jbig2dec_binary=None,
                lzw_maximum_output_length=MAX_PDF_STREAM, run_length_maximum_output_length=MAX_PDF_STREAM,
                zlib_maximum_output_length=MAX_PDF_STREAM, stream_decoding_work_maximum_length=MAX_PDF_STREAM * 3,
                page_tree_maximum_entries=1_000, xform_maximum_invocations_per_extraction=100,
            ), PdfReader(BytesIO(data), root_object_recovery_limit=1_000, xref_stream_maximum_entries=50_000) as pdf):
            if pdf.is_encrypted:
                raise ValueError("This PDF is password-protected. Use an unlocked copy.")
            if len(pdf.pages) > MAX_PAGES:
                raise ValueError(f"Use a PDF with up to {MAX_PAGES} pages.")
            sections = []
            text_length = 0
            for index, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                text_length += len(text)
                if text_length > MAX_TEXT:
                    raise ValueError("This document contains too much text. Upload the relevant pages instead.")
                sections.append((f"Page {index}", text))
            return sections
    except (PyPdfError, RecursionError, IndexError, KeyError, TypeError, OverflowError):
        raise ValueError("The PDF could not be read. Try exporting it again with selectable text.") from None


def docx_sections(data):
    try:
        with ZipFile(BytesIO(data)) as package:
            info = package.getinfo("word/document.xml")
            if info.file_size > MAX_FILE or info.flag_bits & 1:
                raise ValueError("The Word document is too large or password-protected.")
            xml = package.read(info).decode("utf-8-sig")
        if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
            raise ValueError("This Word document uses unsupported XML features.")
        root = ET.fromstring(xml)
        body = root.find(f"{WORD}body")
        if body is None:
            raise ValueError("The Word document does not contain a readable body.")
        paragraphs = ["".join(piece.text or "" for piece in paragraph.iter(f"{WORD}t"))
                      for paragraph in body.iter(f"{WORD}p")]
    except (BadZipFile, DecompressionError, ET.ParseError, UnicodeError, KeyError, NotImplementedError, RuntimeError, OSError):
        raise ValueError("This file could not be read as a Word document.") from None
    return [("Document text", "\n".join(paragraphs))]


def file_sections(filename, data):
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".pdf":
        return pdf_sections(data)
    if suffix == ".docx":
        return docx_sections(data)
    if suffix == ".txt":
        try:
            return [("Document text", data.decode("utf-8-sig"))]
        except UnicodeError:
            raise ValueError("Save text files with UTF-8 encoding.") from None
    raise ValueError("Use a PDF, DOCX or TXT file.")


def chunk_text(text):
    # Overlap keeps a field and its value together when a passage crosses a split.
    words = text.split()
    start = 0
    while start < len(words):
        end = start
        size = 0
        while end < len(words) and size + len(words[end]) < 650:
            size += len(words[end]) + 1
            end += 1
        if end == start:
            start += 1
            continue
        yield " ".join(words[start:end])
        if end == len(words):
            break
        start = max(start + 1, end - 12)


def upload_passages(files, profile):
    reports = []
    passages = []
    for index, file in enumerate(files, 1):
        report = {"number": index}
        reports.append(report)
        try:
            data = file.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ValueError("This document exceeds the 2 MB file limit.")
            sections = file_sections(file.filename, data)
            if sum(len(text) for _, text in sections) > MAX_TEXT:
                raise ValueError("This document contains too much text. Upload the relevant pages instead.")
            file_passages = [
                {"id": f"document-{index}-{part}-{chunk}", "title": f"Document {index} · {label} · Passage {chunk}",
                 "text": passage}
                for part, (label, page) in enumerate(sections, 1)
                for chunk, passage in enumerate(chunk_text(page), 1) if len(tokens(passage)) >= 3
            ]
            if not file_passages:
                raise ValueError("No readable text was found. For scanned pages, use a searchable PDF or a text copy.")
            passages.append(file_passages)
        except ValueError as error:
            report.update(status="skipped", message=str(error))
        else:
            report.update(status="read")

    query = PROFILE_TERMS | tokens(GOALS[profile["goal"]] + " " + (profile["state"] or ""))

    def relevance(passage):
        return len(tokens(passage["text"]) & query)

    ranked = [sorted(items, key=relevance, reverse=True) for items in passages]
    # Reserve one passage per readable upload before adding the highest-ranked remaining passages.
    selected = [items[0] for items in ranked]
    additional = sorted((item for items in ranked for item in items[1:]), key=relevance, reverse=True)
    return reports, (selected + additional)[:MAX_PASSAGES]
