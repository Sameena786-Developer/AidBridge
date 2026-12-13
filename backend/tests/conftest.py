"""Test setup: a throwaway database, upload folder and uploads dir."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Use a temp database and upload folder so real data is never touched.
TMP = Path(tempfile.mkdtemp(prefix="aidbridge-test-"))
os.environ["AIDBRIDGE_DB"] = str(TMP / "test.db")
os.environ["AIDBRIDGE_UPLOADS"] = str(TMP / "uploads")
os.environ["AIDBRIDGE_SECRET"] = "test-secret-not-for-production"
# No network calls during tests.
os.environ["TAVILY_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["DATAGOV_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, main  # noqa: E402


@pytest.fixture(scope="session")
def client():
    db.init_db()
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(scope="session")
def user_token(client):
    r = client.post("/api/auth/register", json={"email": "student@example.com", "password": "secret1234"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="session")
def auth_headers(user_token):
    return {"Authorization": f"Bearer {user_token}"}


@pytest.fixture(scope="session")
def other_headers(client):
    r = client.post("/api/auth/register", json={"email": "second@example.com", "password": "secret1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="session")
def scanned_pdf():
    """A PDF with no text layer, so only OCR can read it."""
    import io

    import fitz
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1000, 400), "white")
    drawer = ImageDraw.Draw(image)
    for index, line in enumerate(("GOVERNMENT OF KARNATAKA", "INCOME CERTIFICATE",
                                  "Name : Ravi Kumar", "Annual Income : 150000",
                                  "Date of issue : 12/06/2026")):
        drawer.text((40, 40 + index * 70), line, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=600, height=300)
    page.insert_image(fitz.Rect(0, 0, 600, 300), stream=buffer.getvalue())
    data = doc.tobytes()
    doc.close()
    return data
