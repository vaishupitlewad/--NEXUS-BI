import os
import sys
import tempfile
import unittest
import base64
import re
import zlib
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(TEMP.name) / 'test.db').as_posix()}"
os.environ["FRONTEND_URLS"] = "https://nexus-test.example"
os.environ.pop("OPENAI_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
import main


class NexusApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        cls.uploads_before = set(main.UPLOADS.iterdir())

    @classmethod
    def tearDownClass(cls):
        for path in set(main.UPLOADS.iterdir()) - cls.uploads_before:
            path.unlink(missing_ok=True)
        main.engine.dispose()
        TEMP.cleanup()

    def register_and_login(self, email="owner@example.test"):
        created = self.client.post("/api/register", json={
            "name": "Portfolio User", "email": email, "password": "strong-password-123"
        })
        self.assertEqual(created.status_code, 200, created.text)
        response = self.client.post("/api/login", json={
            "email": email, "password": "strong-password-123"
        })
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['token']}"}

    def test_auth_upload_analysis_report_and_ai_configuration(self):
        headers = self.register_and_login()
        self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 200)
        upload = self.client.post(
            "/api/upload",
            headers=headers,
            files={"file": ("sales.csv", b"month,revenue\nJan,120\nFeb,150\nMar,180\n", "text/csv")},
        )
        self.assertEqual(upload.status_code, 200, upload.text)
        dataset_id = upload.json()["dataset_id"]
        owner_id = self.client.get("/api/me", headers=headers).json()["id"]
        for uploaded_file in main.UPLOADS.glob(f"{owner_id}_{dataset_id}.*"):
            uploaded_file.unlink()
        analysis = self.client.get(f"/api/analyze/{dataset_id}", headers=headers)
        self.assertEqual(analysis.status_code, 200, analysis.text)
        self.assertEqual(analysis.json()["rows"], 3)
        self.assertEqual(analysis.json()["statistics"]["revenue"]["sum"], 450.0)
        self.assertIn("correlation", analysis.json())
        filtered = self.client.get(f"/api/datasets/{dataset_id}/rows?query=Feb", headers=headers)
        self.assertEqual(filtered.json()["total"], 1)
        pdf = self.client.get(f"/api/report/{dataset_id}", headers=headers)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        pdf_stream = re.search(rb"stream\r?\n(.*?)~>endstream", pdf.content, re.S).group(1) + b"~>"
        pdf_text = zlib.decompress(base64.a85decode(pdf_stream.removesuffix(b"~>")))
        self.assertIn(b"Executive summary", pdf_text)
        self.assertIn(b"Observed trend", pdf_text)
        self.assertIn(b"Business recommendations", pdf_text)
        history = self.client.get("/api/history", headers=headers)
        self.assertEqual(history.status_code, 200)
        self.assertTrue(any(item["dataset_id"] == dataset_id for item in history.json()["reports"]))
        self.assertTrue(any(item["action"] == "report_generated" for item in history.json()["activity"]))
        ai = self.client.post(f"/api/ask/{dataset_id}", headers=headers, json={"question": "Summarize revenue"})
        self.assertEqual(ai.status_code, 503)
        self.assertIn("OPENAI_API_KEY", ai.json()["detail"])
        cleaned = self.client.post(f"/api/datasets/{dataset_id}/clean", headers=headers, json={"drop_duplicates": True})
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        self.assertEqual(self.client.get(f"/api/datasets/{dataset_id}/download", headers=headers).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/datasets/{dataset_id}", headers=headers).status_code, 200)
        self.assertEqual(self.client.get(f"/api/analyze/{dataset_id}", headers=headers).status_code, 404)

    def test_date_aware_forecast_and_dataset_management(self):
        headers = self.register_and_login("forecast@example.test")
        upload = self.client.post("/api/upload", headers=headers, files={
            "file": ("dated.csv", b"date,revenue\n2024-01-01,10\n2024-02-01,20\n2024-02-01,20\n2024-03-01,30\n", "text/csv")
        })
        self.assertEqual(upload.status_code, 200, upload.text)
        dataset_id = upload.json()["dataset_id"]
        listed = self.client.get("/api/datasets", headers=headers).json()["datasets"]
        self.assertTrue(any(item["id"] == dataset_id for item in listed))
        forecast = self.client.get(f"/api/forecast/{dataset_id}?column=revenue&date_column=date&periods=2", headers=headers)
        self.assertEqual(forecast.status_code, 200, forecast.text)
        self.assertTrue(forecast.json()["time_series"])
        self.assertEqual(len(forecast.json()["forecast_dates"]), 2)
        self.assertEqual(len(forecast.json()["confidence_interval_95"]["lower"]), 2)
        self.assertEqual(self.client.get(f"/api/datasets/{dataset_id}/rows?sort_by=revenue&descending=true", headers=headers).json()["total"], 4)
        cleaned = self.client.post(f"/api/datasets/{dataset_id}/clean", headers=headers, json={"drop_duplicates": True})
        self.assertEqual(cleaned.json()["rows"], 3)
        self.assertEqual(self.client.delete(f"/api/datasets/{dataset_id}", headers=headers).status_code, 200)

    def test_registration_rate_limit(self):
        responses = [self.client.post("/api/register", json={
            "name": "Rate Test", "email": f"rate-{index}@example.test", "password": "strong-password-123"
        }) for index in range(6)]
        self.assertEqual(responses[-1].status_code, 429)

    def test_excel_upload(self):
        import io
        import pandas as pd
        headers = self.register_and_login("excel@example.test")
        workbook = io.BytesIO()
        pd.DataFrame({"product": ["A", "B"], "units": [4, 7]}).to_excel(workbook, index=False)
        response = self.client.post(
            "/api/upload", headers=headers,
            files={"file": ("products.xlsx", workbook.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        dataset_id = response.json()["dataset_id"]
        analysis = self.client.get(f"/api/analyze/{dataset_id}", headers=headers)
        self.assertEqual(analysis.status_code, 200, analysis.text)
        self.assertEqual(analysis.json()["statistics"]["units"]["sum"], 11.0)

    def test_dataset_isolation(self):
        owner = self.register_and_login("owner2@example.test")
        upload = self.client.post(
            "/api/upload", headers=owner,
            files={"file": ("data.csv", b"x\n1\n", "text/csv")},
        )
        other = self.register_and_login("other@example.test")
        result = self.client.get(f"/api/analyze/{upload.json()['dataset_id']}", headers=other)
        self.assertEqual(result.status_code, 404)

    def test_loopback_not_in_production_cors_allowlist(self):
        self.assertEqual(main.FRONTEND_ORIGINS, ["https://nexus-test.example"])


if __name__ == "__main__":
    unittest.main()
