"""Multi-format bibliographic parsers & exporters (.ris, .bib, .enw, .nbib, .csv/.tsv)."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import bibtexparser
import rispy
from bibtexparser.bparser import BibTexParser

from crivo.auth import ValidationError
from crivo.dedup import normalize_arxiv_id, normalize_doi, normalize_pmid
from crivo.models import (
    ArticleInput,
    ArticleRecord,
    ReferenceFormat,
    deduplicate_clean_strings,
)

_YEAR_RE = re.compile(r"\b(18\d{2}|19\d{2}|20\d{2})\b")
_BIB_AND_SPLIT_RE = re.compile(r"\s+and\s+", re.IGNORECASE)
_KW_SPLIT_RE = re.compile(r"[;,]\s*")

_RIS_TYPE_LABELS: dict[str, str] = {
    "JOUR": "Journal Article",
    "CONF": "Conference Paper",
    "CPAPER": "Conference Paper",
    "BOOK": "Book",
    "CHAP": "Book Chapter",
    "THES": "Thesis",
    "RPRT": "Technical Report",
    "UNPB": "Preprint",
}

_BIB_TYPE_LABELS: dict[str, str] = {
    "article": "Journal Article",
    "inproceedings": "Conference Paper",
    "conference": "Conference Paper",
    "incollection": "Book Chapter",
    "book": "Book",
    "phdthesis": "Thesis",
    "mastersthesis": "Thesis",
    "techreport": "Technical Report",
    "unpublished": "Preprint",
    "misc": "Preprint / Misc",
}


def _extract_year(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw if 1800 <= raw <= 2100 else None
    match = _YEAR_RE.search(str(raw))
    return int(match.group(1)) if match else None


def _clean_latex(text: str) -> str:
    if not text:
        return ""
    cleaned = (
        text.replace("{", "")
        .replace("}", "")
        .replace(r"\&", "&")
        .replace(r"\%", "%")
        .replace(r"\_", "_")
        .replace("--", "-")
    )
    return " ".join(cleaned.split())


def detect_reference_format(
    filename: str = "",
    content: str = "",
    explicit_format: str | ReferenceFormat | None = None,
) -> ReferenceFormat:
    """Detect bibliographic format from explicit hint, file extension, or content signature."""
    if explicit_format is not None:
        fmt_str = str(explicit_format).strip().lower().lstrip(".")
        if fmt_str == "bibtex":
            return ReferenceFormat.BIB
        if fmt_str == "medline":
            return ReferenceFormat.NBIB
        if fmt_str in ReferenceFormat._value2member_map_:
            return ReferenceFormat(fmt_str)
        raise ValidationError(f"Unsupported reference format '{explicit_format}'.")

    ext = Path(filename).suffix.lower()
    ext_map: dict[str, ReferenceFormat] = {
        ".ris": ReferenceFormat.RIS,
        ".bib": ReferenceFormat.BIB,
        ".bibtex": ReferenceFormat.BIB,
        ".enw": ReferenceFormat.ENW,
        ".ciw": ReferenceFormat.ENW,
        ".nbib": ReferenceFormat.NBIB,
        ".medline": ReferenceFormat.NBIB,
        ".csv": ReferenceFormat.CSV,
        ".tsv": ReferenceFormat.TSV,
        ".xml": ReferenceFormat.XML,
    }
    sample = content.lstrip("\ufeff \t\r\n")[:2000]

    if ext in ext_map:
        return ext_map[ext]

    # Content sniffing for .txt or extensionless inputs
    if sample.startswith("<?xml") or "<PubmedArticleSet" in sample or "<records>" in sample:
        return ReferenceFormat.XML

    # Content sniffing for .txt or extensionless inputs
    if re.search(r"^TY\s{1,2}-\s", sample, flags=re.MULTILINE):
        return ReferenceFormat.RIS
    if re.search(r"^@\w+\s*\{", sample, flags=re.MULTILINE):
        return ReferenceFormat.BIB
    if re.search(r"^%[0TA]\s+", sample, flags=re.MULTILINE):
        return ReferenceFormat.ENW
    if re.search(r"^(?:PMID|TI\s\s|OWN\s)-\s", sample, flags=re.MULTILINE):
        return ReferenceFormat.NBIB
    first_line = sample.splitlines()[0] if sample else ""
    if "\t" in first_line and "title" in first_line.lower():
        return ReferenceFormat.TSV
    if ("," in first_line or ";" in first_line) and "title" in first_line.lower():
        return ReferenceFormat.CSV

    raise ValidationError(
        "Could not auto-detect reference format. Supported formats: .ris, .bib, .enw, .nbib, .csv, .tsv."
    )


# -----------------------------------------------------------------------------
# Format-Specific Parsers
# -----------------------------------------------------------------------------


def parse_ris(content: str) -> tuple[list[ArticleInput], int]:
    """Parse RIS bibliographic records (`rispy`). Returns (articles, skipped_empty_count)."""
    cleaned = content.lstrip("\ufeff")
    if not cleaned.strip():
        return [], 0
    try:
        entries = rispy.loads(cleaned, skip_unknown_tags=False)
    except Exception as exc:
        raise ValidationError(f"Failed to parse RIS content: {exc}") from exc

    articles: list[ArticleInput] = []
    skipped = 0
    for entry in entries:
        title = str(
            entry.get("title")
            or entry.get("primary_title")
            or entry.get("short_title")
            or ""
        ).strip()
        if not title:
            skipped += 1
            continue

        abstract = str(
            entry.get("abstract") or entry.get("notes_abstract") or ""
        ).strip()
        authors = list(entry.get("authors") or entry.get("first_authors") or [])
        year = _extract_year(
            entry.get("year") or entry.get("publication_year") or entry.get("date")
        )
        journal = str(
            entry.get("journal_name")
            or entry.get("secondary_title")
            or entry.get("alternate_title3")
            or ""
        ).strip()
        start_page = str(entry.get("start_page") or "").strip()
        end_page = str(entry.get("end_page") or "").strip()
        pages = f"{start_page}-{end_page}".strip("-") if (start_page or end_page) else ""

        urls = entry.get("urls") or []
        url = urls[0] if isinstance(urls, list) and urls else str(entry.get("url") or "")

        raw_doi = entry.get("doi") or url
        doi = normalize_doi(str(raw_doi) if raw_doi else None)
        pmid = normalize_pmid(entry.get("accession_number") if str(entry.get("accession_number") or "").isdigit() else None)
        arxiv_id = normalize_arxiv_id(url if "arxiv" in url.lower() else None)

        raw_type = str(entry.get("type_of_reference") or "").upper()
        pub_type = _RIS_TYPE_LABELS.get(raw_type, raw_type)

        raw_kw = entry.get("keywords") or []
        keywords = raw_kw if isinstance(raw_kw, list) else _KW_SPLIT_RE.split(str(raw_kw))

        articles.append(
            ArticleInput(
                title=title,
                abstract=abstract,
                authors=[str(a) for a in authors],
                year=year,
                journal=journal,
                volume=str(entry.get("volume") or ""),
                issue=str(entry.get("number") or ""),
                pages=pages,
                doi=doi,
                pmid=pmid,
                arxiv_id=arxiv_id,
                url=str(url),
                language=str(entry.get("language") or ""),
                publication_type=pub_type,
                keywords=[str(k) for k in keywords],
                raw_payload={k: str(v) if not isinstance(v, (str, int, float, list, dict, bool)) else v for k, v in entry.items()},
            )
        )
    return articles, skipped


def parse_bibtex(content: str) -> tuple[list[ArticleInput], int]:
    """Parse BibTeX (`.bib`) entries using `bibtexparser`."""
    cleaned = content.lstrip("\ufeff")
    if not cleaned.strip():
        return [], 0
    try:
        parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
        bib_db = bibtexparser.loads(cleaned, parser=parser)
    except Exception as exc:
        raise ValidationError(f"Failed to parse BibTeX content: {exc}") from exc

    articles: list[ArticleInput] = []
    skipped = 0
    for entry in bib_db.entries:
        title = _clean_latex(str(entry.get("title") or ""))
        if not title:
            skipped += 1
            continue

        raw_authors = _clean_latex(str(entry.get("author") or ""))
        authors = (
            [a.strip() for a in _BIB_AND_SPLIT_RE.split(raw_authors) if a.strip()]
            if raw_authors
            else []
        )
        raw_kw = _clean_latex(str(entry.get("keywords") or entry.get("keyword") or ""))
        keywords = [k for k in _KW_SPLIT_RE.split(raw_kw) if k] if raw_kw else []

        entry_type = str(entry.get("ENTRYTYPE") or "").lower()
        pub_type = _BIB_TYPE_LABELS.get(entry_type, entry_type.title())
        url = str(entry.get("url") or "").strip()

        eprint = str(entry.get("eprint") or "").strip()
        archive_prefix = str(entry.get("archiveprefix") or "").lower()
        arxiv_candidate = (
            eprint
            if (eprint and (archive_prefix == "arxiv" or "arxiv" in url.lower() or re.match(r"^\d{4}\.\d{4,5}", eprint)))
            else (url if "arxiv" in url.lower() else None)
        )

        articles.append(
            ArticleInput(
                title=title,
                abstract=_clean_latex(str(entry.get("abstract") or "")),
                authors=authors,
                year=_extract_year(entry.get("year")),
                journal=_clean_latex(
                    str(entry.get("journal") or entry.get("booktitle") or "")
                ),
                volume=_clean_latex(str(entry.get("volume") or "")),
                issue=_clean_latex(str(entry.get("number") or "")),
                pages=_clean_latex(str(entry.get("pages") or "")),
                doi=normalize_doi(entry.get("doi") or url),
                pmid=normalize_pmid(entry.get("pmid")),
                arxiv_id=normalize_arxiv_id(arxiv_candidate),
                url=url,
                language=_clean_latex(str(entry.get("language") or "")),
                publication_type=pub_type,
                keywords=keywords,
                raw_payload=dict(entry),
            )
        )
    return articles, skipped


def parse_enw(content: str) -> tuple[list[ArticleInput], int]:
    """Parse EndNote / Google Scholar tagged (`.enw`) files."""
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        return [], 0

    # Split into records: blank lines separate records (or a new %0 starts a fresh record)
    records: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    last_tag: str | None = None

    for raw_line in cleaned.split("\n"):
        line = raw_line.rstrip()
        if not line.strip():
            if current:
                records.append(current)
                current = []
                last_tag = None
            continue

        if line.startswith("%") and len(line) >= 3 and line[2] == " ":
            tag = line[:2]
            val = line[3:].strip()
            if tag == "%0" and current:
                records.append(current)
                current = []
            current.append((tag, val))
            last_tag = tag
        elif current and last_tag is not None:
            # Multi-line continuation
            prev_tag, prev_val = current[-1]
            current[-1] = (prev_tag, f"{prev_val} {line.strip()}".strip())

    if current:
        records.append(current)

    articles: list[ArticleInput] = []
    skipped = 0
    for fields in records:
        grouped: dict[str, list[str]] = {}
        for tag, val in fields:
            grouped.setdefault(tag, []).append(val)

        title = " ".join(grouped.get("%T", [])).strip()
        if not title:
            skipped += 1
            continue

        authors = grouped.get("%A", [])
        keywords_raw = grouped.get("%K", [])
        keywords: list[str] = []
        for kw_item in keywords_raw:
            keywords.extend(_KW_SPLIT_RE.split(kw_item))

        url = (grouped.get("%U", [""])[0]).strip()
        raw_doi = (grouped.get("%R", grouped.get("%M", [""]))[0]).strip()

        articles.append(
            ArticleInput(
                title=title,
                abstract=" ".join(grouped.get("%X", [])).strip(),
                authors=authors,
                year=_extract_year(grouped.get("%D", [None])[0]),
                journal=(grouped.get("%J", grouped.get("%B", [""]))[0]).strip(),
                volume=(grouped.get("%V", [""])[0]).strip(),
                issue=(grouped.get("%N", [""])[0]).strip(),
                pages=(grouped.get("%P", [""])[0]).strip(),
                doi=normalize_doi(raw_doi or url),
                pmid=normalize_pmid(url if "pubmed" in url.lower() else None),
                arxiv_id=normalize_arxiv_id(url if "arxiv" in url.lower() else None),
                url=url,
                language=(grouped.get("%G", [""])[0]).strip(),
                publication_type=(grouped.get("%0", [""])[0]).strip(),
                keywords=keywords,
                raw_payload=grouped,
            )
        )
    return articles, skipped


def parse_nbib(content: str) -> tuple[list[ArticleInput], int]:
    """Parse PubMed / MEDLINE (`.nbib`) tagged exports."""
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        return [], 0

    tag_re = re.compile(r"^([A-Z]{2,4})\s*-\s(.*)$")
    records: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] = {}
    active_tag: str | None = None

    for raw_line in cleaned.split("\n"):
        if not raw_line.strip():
            if current:
                records.append(current)
                current = {}
                active_tag = None
            continue

        match = tag_re.match(raw_line)
        if match:
            tag = match.group(1).strip()
            val = match.group(2).strip()
            if tag == "PMID" and "PMID" in current:
                records.append(current)
                current = {}
            current.setdefault(tag, []).append(val)
            active_tag = tag
        elif active_tag and raw_line.startswith(" "):
            current[active_tag][-1] = f"{current[active_tag][-1]} {raw_line.strip()}".strip()

    if current:
        records.append(current)

    articles: list[ArticleInput] = []
    skipped = 0
    for rec in records:
        title = " ".join(rec.get("TI") or rec.get("BTI") or []).strip().rstrip(".")
        # Remove square brackets PubMed wraps around translated titles if whole title is bracketed
        if title.startswith("[") and title.endswith("]"):
            title = title[1:-1].strip()
        if not title:
            skipped += 1
            continue

        authors = rec.get("FAU") or rec.get("AU") or []
        pmid = normalize_pmid((rec.get("PMID") or [None])[0])

        doi: str | None = None
        for id_entry in [*(rec.get("LID") or []), *(rec.get("AID") or [])]:
            if "[doi]" in id_entry.lower():
                candidate = re.sub(r"\s*\[doi\]\s*$", "", id_entry, flags=re.IGNORECASE)
                doi = normalize_doi(candidate)
                if doi:
                    break

        keywords: list[str] = []
        for mesh in [*(rec.get("OT") or []), *(rec.get("MH") or [])]:
            keywords.append(mesh.replace("*", "").strip())

        pub_types = [pt for pt in (rec.get("PT") or []) if pt.lower() != "journal article"] or (
            rec.get("PT") or []
        )
        url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""

        articles.append(
            ArticleInput(
                title=title,
                abstract=" ".join(rec.get("AB") or []).strip(),
                authors=authors,
                year=_extract_year((rec.get("DP") or [None])[0]),
                journal=((rec.get("JT") or rec.get("TA") or [""])[0]).strip(),
                volume=((rec.get("VI") or [""])[0]).strip(),
                issue=((rec.get("IP") or [""])[0]).strip(),
                pages=((rec.get("PG") or [""])[0]).strip(),
                doi=doi,
                pmid=pmid,
                arxiv_id=None,
                url=url,
                language=((rec.get("LA") or [""])[0]).strip(),
                publication_type=pub_types[0] if pub_types else "Journal Article",
                keywords=keywords,
                raw_payload=rec,
            )
        )
    return articles, skipped


_CSV_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title", "document title", "article title", "primary title", "ti", "titulo", "título"),
    "abstract": ("abstract", "ab", "summary", "resumo", "description"),
    "authors": ("authors", "author", "author full names", "au", "autores"),
    "year": ("year", "publication year", "pub year", "py", "ano", "date"),
    "journal": (
        "journal",
        "source title",
        "publication title",
        "journal/book",
        "venue",
        "booktitle",
        "so",
        "periodico",
        "periódico",
    ),
    "volume": ("volume", "vl"),
    "issue": ("issue", "number", "is"),
    "pages": ("pages", "page", "pg"),
    "page_start": ("page start", "start page", "bp"),
    "page_end": ("page end", "end page", "ep"),
    "doi": ("doi", "digital object identifier", "di"),
    "pmid": ("pmid", "pubmed id", "pubmed_id", "pm"),
    "arxiv_id": ("arxiv", "arxiv id", "arxiv_id", "eprint"),
    "url": ("url", "link", "pdf link", "document url"),
    "language": ("language", "language of original document", "la", "idioma"),
    "publication_type": ("publication type", "publication_type", "document type", "type", "pt"),
    "keywords": ("keywords", "author keywords", "kw", "palavras-chave"),
    "index_keywords": ("index keywords", "mesh terms", "keywords plus"),
}


def parse_delimited(
    content: str, *, default_delimiter: str = ","
) -> tuple[list[ArticleInput], int]:
    """Parse `.csv` or `.tsv` exports (Scopus, IEEE Xplore, Web of Science, PubMed CSV, custom)."""
    cleaned = content.lstrip("\ufeff")
    if not cleaned.strip():
        return [], 0

    first_line = cleaned.splitlines()[0]
    if default_delimiter == "\t" or first_line.count("\t") >= 2:
        delimiter = "\t"
    elif first_line.count(";") > first_line.count(","):
        delimiter = ";"
    else:
        delimiter = ","

    reader = csv.DictReader(io.StringIO(cleaned), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValidationError("CSV/TSV file is missing a header row.")

    # Map canonical field -> actual CSV column name
    norm_headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    col_map: dict[str, str] = {}
    for canonical, aliases in _CSV_HEADER_ALIASES.items():
        for alias in aliases:
            if alias in norm_headers:
                col_map[canonical] = norm_headers[alias]
                break

    if "title" not in col_map:
        raise ValidationError(
            "CSV/TSV header must contain a 'Title' (or 'Document Title' / 'Article Title') column."
        )

    articles: list[ArticleInput] = []
    skipped = 0
    for row in reader:
        raw_title = str(row.get(col_map["title"]) or "").strip()
        if not raw_title:
            skipped += 1
            continue

        def _get(field_key: str) -> str:
            col = col_map.get(field_key)
            return str(row.get(col) or "").strip() if col else ""

        raw_authors = _get("authors")
        if ";" in raw_authors:
            authors = [a.strip() for a in raw_authors.split(";") if a.strip()]
        elif " and " in raw_authors.lower():
            authors = [a.strip() for a in _BIB_AND_SPLIT_RE.split(raw_authors) if a.strip()]
        elif raw_authors:
            # Keep single string or split on comma only if there are no Surname, I. pairs
            authors = [raw_authors]
        else:
            authors = []

        pages = _get("pages")
        if not pages:
            p_start, p_end = _get("page_start"), _get("page_end")
            if p_start or p_end:
                pages = f"{p_start}-{p_end}".strip("-")

        kw_parts: list[str] = []
        for kw_field in ("keywords", "index_keywords"):
            raw_kw = _get(kw_field)
            if raw_kw:
                kw_parts.extend(_KW_SPLIT_RE.split(raw_kw))

        url = _get("url")
        articles.append(
            ArticleInput(
                title=raw_title,
                abstract=_get("abstract"),
                authors=authors,
                year=_extract_year(_get("year")),
                journal=_get("journal"),
                volume=_get("volume"),
                issue=_get("issue"),
                pages=pages,
                doi=normalize_doi(_get("doi") or url),
                pmid=normalize_pmid(_get("pmid")),
                arxiv_id=normalize_arxiv_id(_get("arxiv_id") or (url if "arxiv" in url.lower() else None)),
                url=url,
                language=_get("language"),
                publication_type=_get("publication_type"),
                keywords=kw_parts,
                raw_payload={k: v for k, v in row.items() if k is not None and v is not None},
            )
        )
    return articles, skipped


def _xml_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return " ".join("".join(elem.itertext()).split()).strip()


def _parse_pubmed_xml(root: ET.Element) -> tuple[list[ArticleInput], int]:
    articles: list[ArticleInput] = []
    skipped = 0
    for pubmed_art in root.findall(".//PubmedArticle"):
        title_elem = pubmed_art.find(".//Article/ArticleTitle")
        title = _xml_text(title_elem).rstrip(".")
        if title.startswith("[") and title.endswith("]"):
            title = title[1:-1].strip()
        if not title:
            skipped += 1
            continue

        abstract_parts = [
            f"{ab.attrib['Label']}: {_xml_text(ab)}"
            if ab.attrib.get("Label")
            else _xml_text(ab)
            for ab in pubmed_art.findall(".//Article/Abstract/AbstractText")
            if _xml_text(ab)
        ]
        abstract = " ".join(abstract_parts).strip()

        authors: list[str] = []
        for au in pubmed_art.findall(".//Article/AuthorList/Author"):
            last = _xml_text(au.find("LastName"))
            fore = _xml_text(au.find("ForeName"))
            coll = _xml_text(au.find("CollectiveName"))
            if last and fore:
                authors.append(f"{last}, {fore}")
            elif last:
                authors.append(last)
            elif coll:
                authors.append(coll)

        year = _extract_year(
            _xml_text(pubmed_art.find(".//JournalIssue/PubDate/Year"))
            or _xml_text(pubmed_art.find(".//JournalIssue/PubDate/MedlineDate"))
        )
        journal = _xml_text(pubmed_art.find(".//Article/Journal/Title")) or _xml_text(
            pubmed_art.find(".//Article/Journal/ISOAbbreviation")
        )
        volume = _xml_text(pubmed_art.find(".//JournalIssue/Volume"))
        issue = _xml_text(pubmed_art.find(".//JournalIssue/Issue"))
        pages = _xml_text(pubmed_art.find(".//Article/Pagination/MedlinePgn"))
        pmid = normalize_pmid(_xml_text(pubmed_art.find(".//MedlineCitation/PMID")))

        doi: str | None = None
        for aid in pubmed_art.findall(".//PubmedData/ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "doi":
                doi = normalize_doi(_xml_text(aid))
                if doi:
                    break
        if not doi:
            for eloc in pubmed_art.findall(".//Article/ELocationID"):
                if eloc.attrib.get("EIdType") == "doi":
                    doi = normalize_doi(_xml_text(eloc))
                    if doi:
                        break

        keywords = [
            _xml_text(kw)
            for kw in [
                *pubmed_art.findall(".//MedlineCitation/KeywordList/Keyword"),
                *pubmed_art.findall(".//MedlineCitation/MeshHeadingList/MeshHeading/DescriptorName"),
            ]
            if _xml_text(kw)
        ]
        language = _xml_text(pubmed_art.find(".//Article/Language"))
        pub_types = [
            _xml_text(pt)
            for pt in pubmed_art.findall(".//Article/PublicationTypeList/PublicationType")
            if _xml_text(pt)
        ]
        pub_type = next(
            (p for p in pub_types if p.lower() != "journal article"),
            pub_types[0] if pub_types else "Journal Article",
        )
        url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""

        articles.append(
            ArticleInput(
                title=title,
                abstract=abstract,
                authors=authors,
                year=year,
                journal=journal,
                volume=volume,
                issue=issue,
                pages=pages,
                doi=doi,
                pmid=pmid,
                arxiv_id=None,
                url=url,
                language=language,
                publication_type=pub_type,
                keywords=keywords,
                raw_payload={"xml_flavor": "pubmed", "pmid": pmid},
            )
        )
    return articles, skipped


def _parse_endnote_xml(root: ET.Element) -> tuple[list[ArticleInput], int]:
    articles: list[ArticleInput] = []
    skipped = 0
    for rec in root.findall(".//records/record"):
        title = _xml_text(rec.find(".//titles/title")) or _xml_text(
            rec.find(".//titles/secondary-title")
        )
        if not title:
            skipped += 1
            continue

        authors = [
            _xml_text(a)
            for a in rec.findall(".//contributors/authors/author")
            if _xml_text(a)
        ]
        year = _extract_year(_xml_text(rec.find(".//dates/year")))
        journal = _xml_text(rec.find(".//periodical/full-title")) or _xml_text(
            rec.find(".//titles/secondary-title")
        )
        abstract = _xml_text(rec.find(".//abstract"))
        volume = _xml_text(rec.find(".//volume"))
        issue = _xml_text(rec.find(".//number"))
        pages = _xml_text(rec.find(".//pages"))
        url = _xml_text(rec.find(".//urls/related-urls/url")) or _xml_text(
            rec.find(".//urls/web-urls/url")
        )
        raw_doi = _xml_text(rec.find(".//electronic-resource-num"))
        doi = normalize_doi(raw_doi or url)
        pmid = normalize_pmid(_xml_text(rec.find(".//accession-num")) or url)
        arxiv_id = normalize_arxiv_id(url if "arxiv" in url.lower() else None)
        keywords = [
            _xml_text(kw)
            for kw in rec.findall(".//keywords/keyword")
            if _xml_text(kw)
        ]
        language = _xml_text(rec.find(".//language"))
        ref_type = rec.find(".//ref-type")
        pub_type = (
            ref_type.attrib.get("name", "").strip()
            if ref_type is not None
            else ""
        )

        articles.append(
            ArticleInput(
                title=title,
                abstract=abstract,
                authors=authors,
                year=year,
                journal=journal,
                volume=volume,
                issue=issue,
                pages=pages,
                doi=doi,
                pmid=pmid,
                arxiv_id=arxiv_id,
                url=url,
                language=language,
                publication_type=pub_type,
                keywords=keywords,
                raw_payload={"xml_flavor": "endnote"},
            )
        )
    return articles, skipped


def parse_xml(content: str) -> tuple[list[ArticleInput], int]:
    """Parse PubMed XML (`<PubmedArticleSet>`) or EndNote XML (`<xml><records>`)."""
    cleaned = content.lstrip("\ufeff").strip()
    if not cleaned:
        return [], 0
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise ValidationError(f"Failed to parse XML content: {exc}") from exc

    if root.tag == "PubmedArticleSet" or root.find(".//PubmedArticle") is not None:
        return _parse_pubmed_xml(root)
    if root.find(".//records/record") is not None or root.tag == "records":
        return _parse_endnote_xml(root)
    raise ValidationError(
        "Unrecognized XML structure. Supported formats: PubMed XML (<PubmedArticleSet>) and EndNote XML (<records>)."
    )


def parse_references(
    content: str,
    *,
    filename: str = "",
    explicit_format: str | ReferenceFormat | None = None,
) -> tuple[ReferenceFormat, list[ArticleInput], int]:
    """Auto-detect and parse any supported bibliographic reference file into `ArticleInput` items."""
    fmt = detect_reference_format(
        filename=filename, content=content, explicit_format=explicit_format
    )
    if fmt == ReferenceFormat.RIS:
        items, skipped = parse_ris(content)
    elif fmt == ReferenceFormat.BIB:
        items, skipped = parse_bibtex(content)
    elif fmt == ReferenceFormat.ENW:
        items, skipped = parse_enw(content)
    elif fmt == ReferenceFormat.NBIB:
        items, skipped = parse_nbib(content)
    elif fmt == ReferenceFormat.TSV:
        items, skipped = parse_delimited(content, default_delimiter="\t")
    elif fmt == ReferenceFormat.CSV:
        items, skipped = parse_delimited(content, default_delimiter=",")
    elif fmt == ReferenceFormat.XML:
        items, skipped = parse_xml(content)
    else:
        raise ValidationError(f"Format '{fmt}' cannot be parsed from text file.")
    return fmt, items, skipped


# -----------------------------------------------------------------------------
# Reference Exporters (.ris, .bib, .csv)
# -----------------------------------------------------------------------------


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection without mutating stored source records."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value)
    if text and (text[0] in _CSV_FORMULA_PREFIXES or text.lstrip().startswith(_CSV_FORMULA_PREFIXES)):
        return "'" + text
    return text


def _map_ris_type(art: ArticleRecord) -> str:
    raw_val = getattr(art, "raw_payload", None)
    raw = raw_val if isinstance(raw_val, dict) else {}
    raw_ty = str(raw.get("type_of_reference") or "").strip().upper()
    if raw_ty in _RIS_TYPE_LABELS or raw_ty in {"ELEC", "MGZN", "NEWS", "GEN", "COMP", "DATA"}:
        return raw_ty
    pt = (art.publication_type or "").strip().lower()
    if any(k in pt for k in ("conference", "proceeding", "inproceedings", "cpaper")):
        return "CONF"
    if any(k in pt for k in ("chapter", "incollection", "inbook")):
        return "CHAP"
    if "book" in pt:
        return "BOOK"
    if any(k in pt for k in ("thesis", "dissertation")):
        return "THES"
    if any(k in pt for k in ("report", "techreport")):
        return "RPRT"
    if any(k in pt for k in ("preprint", "unpublished", "working paper")):
        return "UNPB"
    return "JOUR"


def _map_bibtex_type(art: ArticleRecord) -> str:
    raw_val = getattr(art, "raw_payload", None)
    raw = raw_val if isinstance(raw_val, dict) else {}
    raw_et = str(raw.get("ENTRYTYPE") or "").strip().lower()
    if raw_et in _BIB_TYPE_LABELS or raw_et in {"proceedings", "manual", "booklet"}:
        return raw_et
    pt = (art.publication_type or "").strip().lower()
    if any(k in pt for k in ("conference", "proceeding", "inproceedings", "cpaper")):
        return "inproceedings"
    if any(k in pt for k in ("chapter", "incollection", "inbook")):
        return "incollection"
    if "book" in pt:
        return "book"
    if "master" in pt:
        return "mastersthesis"
    if any(k in pt for k in ("thesis", "dissertation", "phd")):
        return "phdthesis"
    if any(k in pt for k in ("report", "techreport")):
        return "techreport"
    if any(k in pt for k in ("preprint", "unpublished")):
        return "unpublished"
    if "misc" in pt:
        return "misc"
    return "article"


def export_ris(articles: list[ArticleRecord]) -> str:
    """Serialize articles into standard RIS format preserving publication type and identifiers."""
    blocks: list[str] = []
    for art in articles:
        raw_val = getattr(art, "raw_payload", None)
        raw = raw_val if isinstance(raw_val, dict) else {}
        ris_ty = _map_ris_type(art)
        lines = [f"TY  - {ris_ty}", f"TI  - {art.title}"]
        for author in art.authors:
            lines.append(f"AU  - {author}")
        if art.abstract:
            lines.append(f"AB  - {art.abstract}")
        if art.year is not None:
            lines.append(f"PY  - {art.year}")
        if art.journal:
            lines.append(f"JO  - {art.journal}")
        if art.volume:
            lines.append(f"VL  - {art.volume}")
        if art.issue:
            lines.append(f"IS  - {art.issue}")
        if art.pages:
            lines.append(f"SP  - {art.pages}")
        if art.doi:
            lines.append(f"DO  - {art.doi}")
        if art.pmid:
            lines.append(f"AN  - {art.pmid}")
        if art.url:
            lines.append(f"UR  - {art.url}")
        if art.language:
            lines.append(f"LA  - {art.language}")
        if raw.get("issn"):
            lines.append(f"SN  - {raw['issn']}")
        elif raw.get("isbn"):
            lines.append(f"SN  - {raw['isbn']}")
        if raw.get("publisher"):
            lines.append(f"PB  - {raw['publisher']}")
        for kw in art.keywords:
            lines.append(f"KW  - {kw}")
        lines.append("ER  - ")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_bibtex(articles: list[ArticleRecord]) -> str:
    """Serialize articles into BibTeX format preserving entry type and key metadata."""
    entries: list[str] = []
    for idx, art in enumerate(articles, start=1):
        raw_val = getattr(art, "raw_payload", None)
        raw = raw_val if isinstance(raw_val, dict) else {}
        entry_type = _map_bibtex_type(art)
        first_author = re.sub(r"[^a-zA-Z0-9]", "", art.authors[0].split()[0]) if art.authors else "ref"
        cite_key = f"{first_author.lower()}{art.year or 'nd'}_{idx}"
        fields: list[tuple[str, str]] = [("title", art.title)]
        if art.authors:
            fields.append(("author", " and ".join(art.authors)))
        if art.year is not None:
            fields.append(("year", str(art.year)))
        if art.journal:
            if entry_type in {"inproceedings", "incollection", "conference"}:
                fields.append(("booktitle", str(raw.get("booktitle") or art.journal)))
            else:
                fields.append(("journal", art.journal))
        elif raw.get("booktitle"):
            fields.append(("booktitle", str(raw["booktitle"])))
        if raw.get("publisher"):
            fields.append(("publisher", str(raw["publisher"])))
        if raw.get("institution"):
            fields.append(("institution", str(raw["institution"])))
        if raw.get("school"):
            fields.append(("school", str(raw["school"])))
        if art.volume:
            fields.append(("volume", art.volume))
        if art.issue:
            fields.append(("number", art.issue))
        if art.pages:
            fields.append(("pages", art.pages))
        if art.doi:
            fields.append(("doi", art.doi))
        if art.pmid:
            fields.append(("pmid", art.pmid))
        if art.arxiv_id:
            fields.append(("eprint", art.arxiv_id))
        if art.url:
            fields.append(("url", art.url))
        if art.language:
            fields.append(("language", art.language))
        if art.abstract:
            fields.append(("abstract", art.abstract))
        if art.keywords:
            fields.append(("keywords", ", ".join(art.keywords)))

        rendered_fields = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
        entries.append(f"@{entry_type}{{{cite_key},\n{rendered_fields}\n}}")
    return "\n\n".join(entries) + ("\n" if entries else "")


def export_enw(articles: list[ArticleRecord]) -> str:
    """Serialize articles into EndNote Tagged (`.enw`) format."""
    blocks: list[str] = []
    for art in articles:
        pub_type = art.publication_type.strip() or "Journal Article"
        lines = [f"%0 {pub_type}", f"%T {art.title}"]
        for author in art.authors:
            lines.append(f"%A {author}")
        if art.year is not None:
            lines.append(f"%D {art.year}")
        if art.journal:
            lines.append(f"%J {art.journal}")
        if art.volume:
            lines.append(f"%V {art.volume}")
        if art.issue:
            lines.append(f"%N {art.issue}")
        if art.pages:
            lines.append(f"%P {art.pages}")
        if art.doi:
            lines.append(f"%R {art.doi}")
        if art.url:
            lines.append(f"%U {art.url}")
        if art.language:
            lines.append(f"%G {art.language}")
        if art.abstract:
            lines.append(f"%X {art.abstract}")
        for kw in art.keywords:
            lines.append(f"%K {kw}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_csv(articles: list[ArticleRecord]) -> str:
    """Serialize articles into UTF-8 CSV format with formula-injection protection."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "title",
            "authors",
            "year",
            "journal",
            "volume",
            "issue",
            "pages",
            "doi",
            "pmid",
            "arxiv_id",
            "url",
            "language",
            "publication_type",
            "keywords",
            "abstract",
            "stage",
            "consensus_tiab",
            "consensus_fulltext",
            "consensus_exclusion_reason",
            "ai_rating",
            "labels",
        ]
    )
    for art in articles:
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in (
                    art.id,
                    art.title,
                    "; ".join(art.authors),
                    art.year if art.year is not None else "",
                    art.journal,
                    art.volume,
                    art.issue,
                    art.pages,
                    art.doi or "",
                    art.pmid or "",
                    art.arxiv_id or "",
                    art.url,
                    art.language,
                    art.publication_type,
                    "; ".join(art.keywords),
                    art.abstract,
                    art.stage.value,
                    art.consensus_tiab.value,
                    art.consensus_fulltext.value,
                    art.consensus_exclusion_reason or "",
                    art.ai_rating if art.ai_rating is not None else "",
                    "; ".join(art.labels),
                )
            ]
        )
    return buf.getvalue()


_PDF_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.IGNORECASE)
_PDF_PMID_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
_PDF_ARXIV_RE = re.compile(r"\barXiv\s*:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
_PDF_REF_HEADING_RE = re.compile(
    r"^\s*(?:references|bibliography|refer[eê]ncias(?:\s+bibliogr[aá]ficas)?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_PDF_ABSTRACT_RE = re.compile(
    r"(?:^|\n)\s*abstract\s*[:.\-]?\s*(.+?)(?=\n\s*(?:1[\.\s]|introduction|keywords|background|methods)\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_JATS_TAG_RE = re.compile(r"<[^>]+>")


def _strip_front_section(text: str) -> str:
    """Truncate text before the References/Bibliography section so cited DOIs are ignored."""
    match = _PDF_REF_HEADING_RE.search(text)
    if match:
        return text[: match.start()]
    return text


def _clean_doi_candidate(raw: str) -> str | None:
    cleaned = raw.strip().rstrip(".,;)]}>\"'")
    return normalize_doi(cleaned)


def extract_pdf_identifiers_and_heuristics(
    filename: str,
    pages: list[Any],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Extract normalized DOIs, PMIDs, arXiv IDs, and heuristic bibliographic fields
    from PDF metadata, filename, and front pages (excluding References section).
    """
    meta = metadata or {}
    meta_title = str(meta.get("title") or "").strip()
    meta_author = str(meta.get("author") or "").strip()
    meta_subject = str(meta.get("subject") or "").strip()
    meta_keywords = str(meta.get("keywords") or "").strip()

    front_pages: list[str] = []
    for p in pages[:2]:
        text_val = getattr(p, "text", None)
        if text_val is None and isinstance(p, dict):
            text_val = p.get("text", "")
        if text_val:
            front_pages.append(_strip_front_section(str(text_val)))

    stem_raw = Path(filename or "").stem.replace("_", "/")
    scan_corpus = "\n".join(
        part
        for part in [
            meta_title,
            meta_subject,
            meta_keywords,
            filename,
            stem_raw,
            *front_pages,
        ]
        if part
    )

    candidate_dois: list[str] = []
    seen_dois: set[str] = set()
    for match in _PDF_DOI_RE.finditer(scan_corpus):
        cand = _clean_doi_candidate(match.group(1))
        if cand and cand not in seen_dois:
            seen_dois.add(cand)
            candidate_dois.append(cand)

    pmids: list[str] = []
    for match in _PDF_PMID_RE.finditer(scan_corpus):
        cand_pmid = normalize_pmid(match.group(1))
        if cand_pmid and cand_pmid not in pmids:
            pmids.append(cand_pmid)

    arxiv_ids: list[str] = []
    for match in _PDF_ARXIV_RE.finditer(scan_corpus):
        cand_ax = normalize_arxiv_id(match.group(1))
        if cand_ax and cand_ax not in arxiv_ids:
            arxiv_ids.append(cand_ax)
    stem_arxiv = normalize_arxiv_id(Path(filename or "").stem)
    if stem_arxiv and stem_arxiv not in arxiv_ids:
        arxiv_ids.append(stem_arxiv)

    # Heuristic title
    generic_titles = {"untitled", "microsoft word", "document", "slide 1", "paper"}
    title = ""
    if meta_title and meta_title.casefold() not in generic_titles and len(meta_title) >= 6:
        title = " ".join(meta_title.split())
    if not title and front_pages:
        lines = [
            " ".join(ln.split())
            for ln in front_pages[0].splitlines()
            if len(ln.strip()) >= 8
            and not ln.strip().lower().startswith(("http://", "https://", "doi:", "arxiv:"))
        ]
        if lines:
            title = lines[0][:300]
    if not title:
        cleaned_stem = " ".join(Path(filename or "Uploaded PDF").stem.replace("_", " ").replace("-", " ").split())
        title = cleaned_stem or "Uploaded PDF"

    # Heuristic authors
    authors: list[str] = []
    if meta_author:
        raw_parts = re.split(r"[;,]|\s+and\s+", meta_author)
        authors = deduplicate_clean_strings(raw_parts)

    # Heuristic year
    year: int | None = None
    for probe in [str(meta.get("creationDate") or ""), *front_pages]:
        yr = _extract_year(probe)
        if yr is not None:
            year = yr
            break

    # Heuristic abstract
    abstract = ""
    if front_pages:
        abs_match = _PDF_ABSTRACT_RE.search(front_pages[0])
        if abs_match:
            abstract = " ".join(abs_match.group(1).split())[:2000]
        elif len(front_pages[0].strip()) >= 40:
            abstract = " ".join(front_pages[0].split())[:1500]

    return {
        "candidate_dois": candidate_dois,
        "detected_doi": candidate_dois[0] if len(candidate_dois) == 1 else None,
        "detected_pmid": pmids[0] if pmids else None,
        "detected_arxiv_id": arxiv_ids[0] if arxiv_ids else None,
        "title": title,
        "authors": authors,
        "year": year,
        "abstract": abstract,
        "keywords": deduplicate_clean_strings(re.split(r"[;,]", meta_keywords)) if meta_keywords else [],
    }


def parse_crossref_message_to_article(
    message: dict[str, Any],
    *,
    fallback_doi: str | None = None,
    fallback_pmid: str | None = None,
    fallback_arxiv_id: str | None = None,
) -> ArticleInput:
    """Convert a CrossRef `/works/{doi}` `message` payload into an `ArticleInput`."""
    titles = message.get("title") or []
    title = " ".join(str(titles[0]).split()) if isinstance(titles, list) and titles else str(titles or "").strip()
    if not title:
        title = fallback_doi or "Untitled CrossRef Record"

    authors: list[str] = []
    for a in message.get("author") or []:
        if not isinstance(a, dict):
            continue
        family = str(a.get("family") or "").strip()
        given = str(a.get("given") or "").strip()
        name = f"{family}, {given}".strip(", ") if (family or given) else str(a.get("name") or "").strip()
        if name:
            authors.append(name)

    year: int | None = None
    for date_key in ("published-print", "published-online", "published", "issued", "created"):
        part = (message.get(date_key) or {}).get("date-parts")
        if isinstance(part, list) and part and isinstance(part[0], list) and part[0]:
            year = _extract_year(part[0][0])
            if year is not None:
                break

    containers = message.get("container-title") or []
    journal = str(containers[0]).strip() if isinstance(containers, list) and containers else str(containers or "").strip()
    raw_abs = str(message.get("abstract") or "")
    abstract = " ".join(_JATS_TAG_RE.sub(" ", raw_abs).split()) if raw_abs else ""
    doi = normalize_doi(str(message.get("DOI") or fallback_doi or "")) or fallback_doi

    return ArticleInput(
        title=title,
        abstract=abstract,
        authors=deduplicate_clean_strings(authors),
        year=year,
        journal=journal,
        volume=str(message.get("volume") or "").strip(),
        issue=str(message.get("issue") or "").strip(),
        pages=str(message.get("page") or "").strip(),
        doi=doi,
        pmid=fallback_pmid,
        arxiv_id=fallback_arxiv_id,
        url=str(message.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip(),
        language=str(message.get("language") or "").strip(),
        publication_type=str(message.get("type") or "").strip(),
        keywords=deduplicate_clean_strings([str(s) for s in (message.get("subject") or [])]),
        raw_payload={"source": "crossref", "crossref": message},
    )


def parse_openalex_work_to_article(
    work: dict[str, Any],
    *,
    fallback_doi: str | None = None,
    fallback_pmid: str | None = None,
    fallback_arxiv_id: str | None = None,
) -> ArticleInput:
    """Convert an OpenAlex `/works/{id}` payload into an `ArticleInput`."""
    title = " ".join(str(work.get("title") or work.get("display_name") or "").split())
    if not title:
        title = fallback_doi or "Untitled OpenAlex Record"

    authors: list[str] = []
    for auth in work.get("authorships") or []:
        if not isinstance(auth, dict):
            continue
        author_obj = auth.get("author") or {}
        name = str(author_obj.get("display_name") or auth.get("raw_author_name") or "").strip()
        if name:
            authors.append(name)

    year = _extract_year(work.get("publication_year"))
    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    journal = str(source_obj.get("display_name") or "").strip()

    abstract = ""
    inv_idx = work.get("abstract_inverted_index")
    if isinstance(inv_idx, dict) and inv_idx:
        positions: list[tuple[int, str]] = []
        for word, locs in inv_idx.items():
            if isinstance(locs, list):
                for pos in locs:
                    if isinstance(pos, int):
                        positions.append((pos, str(word)))
        if positions:
            positions.sort(key=lambda item: item[0])
            abstract = " ".join(w for _, w in positions)

    doi = normalize_doi(str(work.get("doi") or fallback_doi or "")) or fallback_doi
    ids_obj = work.get("ids") or {}
    pmid = normalize_pmid(str(ids_obj.get("pmid") or fallback_pmid or "")) or fallback_pmid

    concepts = [
        str(c.get("display_name") or "").strip()
        for c in (work.get("concepts") or [])[:8]
        if isinstance(c, dict) and c.get("display_name")
    ]

    return ArticleInput(
        title=title,
        abstract=abstract,
        authors=deduplicate_clean_strings(authors),
        year=year,
        journal=journal,
        doi=doi,
        pmid=pmid,
        arxiv_id=fallback_arxiv_id,
        url=str(work.get("id") or (f"https://doi.org/{doi}" if doi else "")).strip(),
        language=str(work.get("language") or "").strip(),
        publication_type=str(work.get("type") or "").strip(),
        keywords=deduplicate_clean_strings(concepts),
        raw_payload={"source": "openalex", "openalex_id": work.get("id")},
    )

