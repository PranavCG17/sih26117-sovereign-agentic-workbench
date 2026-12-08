import csv
import hashlib
import io
from pathlib import Path
from typing import Tuple


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_CHARACTERS = 150_000
TEXT_EXTENSIONS = {".txt", ".md"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf", ".csv"}


class DocumentProcessingError(ValueError):
    pass


def decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise DocumentProcessingError("The text file encoding could not be decoded.") from exc


def extract_document_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentProcessingError("Files must be 20 MB or smaller.")

    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentProcessingError("Supported document formats are PDF, TXT, MD and CSV.")

    if extension in TEXT_EXTENSIONS:
        extracted = decode_text(data)
    elif extension == ".csv":
        try:
            source = io.StringIO(decode_text(data))
            rows = csv.reader(source)
            extracted = "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)
        except csv.Error as exc:
            raise DocumentProcessingError("That CSV file could not be parsed.") from exc
    else:
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as exc:
            raise DocumentProcessingError(
                "PDF support is unavailable. Install the lightweight `pypdf` package."
            ) from exc
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise DocumentProcessingError("Encrypted PDFs cannot be indexed.")
            pages = [page.extract_text() or "" for page in reader.pages[:500]]
            extracted = "\n".join(pages)
        except DocumentProcessingError:
            raise
        except (PdfReadError, OSError, ValueError) as exc:
            raise DocumentProcessingError("This PDF could not be read or contains invalid data.") from exc

    extracted = extracted.strip()
    if not extracted:
        raise DocumentProcessingError("No searchable text was found in that file.")
    if len(extracted) > MAX_EXTRACTED_CHARACTERS:
        extracted = extracted[:MAX_EXTRACTED_CHARACTERS]
    return extracted


def prepare_document(filename: str, data: bytes) -> Tuple[str, str, int]:
    content = extract_document_text(filename, data)
    file_hash = hashlib.sha256(data).hexdigest()
    return content, file_hash, len(data)
