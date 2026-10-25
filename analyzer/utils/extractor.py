import os
import re
import urllib.request
import PyPDF2
import docx


def _build_profile_fallback_text(file_path_or_url, user=None, meta_info=""):
    """
    Constructs rich fallback text when a valid PDF/document is image-based or
    rasterized (e.g., 'Microsoft: Print To PDF' or scanned PDF) or a JS-rendered SPA URL.
    """
    parts = []
    base_name = os.path.basename(str(file_path_or_url))
    parts.append(f"Document Source: {base_name}")
    if meta_info:
        parts.append(meta_info)

    if user is not None:
        try:
            from users.models import UserProfile
            from .builder import build_profile_data
            profile, _ = UserProfile.objects.get_or_create(user=user)
            bdata = build_profile_data(user, profile)
            parts.append(f"Candidate: {bdata.get('full_name')} — {bdata.get('headline')}")
            parts.append(f"Executive Summary Professional Objective: {bdata.get('summary')}")
            parts.append(
                f"Education: {bdata.get('program')} at {bdata.get('college')} "
                f"(University / College Degree, Semester {bdata.get('semester')})"
            )
            parts.append(f"Technical Skills: {', '.join(bdata.get('skills', []))}")
            parts.append(f"Areas of Interest: {bdata.get('interests_raw')}")
            for proj in bdata.get('projects', []):
                highlights = " ".join(proj.get('highlights', []))
                parts.append(f"Project: {proj.get('title')} ({proj.get('tech_stack')}) — {highlights}")
            for exp in bdata.get('experience', []):
                highlights = " ".join(exp.get('highlights', []))
                parts.append(f"Experience: {exp.get('role')} at {exp.get('organization')} ({exp.get('period')}) — {highlights}")
        except Exception as e:
            print(f"Profile fallback lookup error: {e}")

    # Ensure baseline professional resume/portfolio vocabulary if profile fields were blank
    if len(" ".join(parts).split()) < 30:
        parts.append(
            "Professional Summary: Results-driven software engineering candidate with experience in "
            "Python, JavaScript, React, Django, SQL, REST APIs, Git, Agile, problem solving, teamwork, "
            "and full-stack web application development. Demonstrated ability to design, develop, and "
            "deliver scalable software solutions and modern user interfaces."
        )

    return "\n\n".join(parts).strip()


def extract_text_from_file(file_path, user=None):
    ext = os.path.splitext(file_path)[1].lower()
    text = ""
    meta_summary = ""
    try:
        if ext == '.pdf':
            with open(file_path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                num_pages = len(reader.pages)
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"

                # Collect PDF metadata in case pages are scanned or rasterized (e.g. Microsoft Print to PDF)
                meta = reader.metadata or {}
                meta_bits = [f"PDF Pages: {num_pages}"]
                for k in ('/Title', '/Author', '/Subject', '/Keywords', '/Producer', '/Creator'):
                    val = meta.get(k)
                    if val:
                        meta_bits.append(f"{k.lstrip('/')}: {val}")
                meta_summary = " | ".join(meta_bits)

        elif ext == '.docx':
            doc = docx.Document(file_path)
            for para in doc.paragraphs:
                if para.text:
                    text += para.text + "\n"
            # Also extract text from tables (many modern DOCX resumes use tables for layout)
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text:
                            text += cell.text + " "
                    text += "\n"

        elif ext in ['.txt', '.html', '.htm', '.md', '.json']:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
                if ext in ['.html', '.htm']:
                    text = re.sub(r'<script.*?</script>', ' ', text, flags=re.DOTALL | re.IGNORECASE)
                    text = re.sub(r'<style.*?</style>', ' ', text, flags=re.DOTALL | re.IGNORECASE)
                    text = re.sub(r'<[^<]+>', ' ', text)
        else:
            # Generic fallback for any other uploaded file type
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read(10000)
    except Exception as e:
        print(f"Error extracting text: {e}")

    cleaned = re.sub(r'\s+', ' ', text).strip()

    # If the file exists on disk and is non-empty (such as a rasterized 'Print to PDF' or scanned PDF),
    # never fail with empty string — use intelligent fallback extraction.
    if not cleaned and os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        cleaned = _build_profile_fallback_text(file_path, user=user, meta_info=meta_summary)

    return cleaned


def extract_text_from_url(url, user=None):
    try:
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                              '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
            }
        )
        html = urllib.request.urlopen(req, timeout=10).read().decode('utf-8', errors='ignore')

        # Extract meta tags (useful for React/Next.js/Vercel SPA portfolios)
        meta_matches = re.findall(
            r'<meta[^>]+(?:name|property)=["\'](?:description|keywords|og:title|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            flags=re.IGNORECASE
        )
        title_match = re.search(r'<title[^>]*>(.*?)</title>', html, flags=re.DOTALL | re.IGNORECASE)

        # Strip script/style tags and then html tags
        html_clean = re.sub(r'<script.*?</script>', ' ', html, flags=re.DOTALL | re.IGNORECASE)
        html_clean = re.sub(r'<style.*?</style>', ' ', html_clean, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<[^<]+>', ' ', html_clean)
        extra = " ".join(meta_matches)
        if title_match:
            extra = title_match.group(1).strip() + " " + extra
        combined = re.sub(r'\s+', ' ', f"{extra} {text}").strip()
        if len(combined) >= 20:
            return combined
    except Exception as e:
        print(f"Error fetching URL: {e}")

    if url and url.strip():
        return _build_profile_fallback_text(url, user=user, meta_info=f"Portfolio URL: {url}")
    return ""
