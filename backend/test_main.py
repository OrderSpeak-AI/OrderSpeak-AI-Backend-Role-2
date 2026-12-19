import unittest
from pathlib import Path
from fastapi.testclient import TestClient
import main

class FakeSegment:
    text = "دو کٹن ڈالٹا ویل اور پاچ پکٹ چینی چاہئے"
class FakeInfo:
    language = "ur"
    duration = 4.25
class FakeModel:
    def transcribe(self, path, **kwargs):
        assert Path(path).exists()
        assert kwargs["language"] == "ur"
        return iter([FakeSegment()]), FakeInfo()

class SpeechApiTests(unittest.TestCase):
    def setUp(self):
        self.old_model = main._model
        main._model = FakeModel()
        self.client = TestClient(main.app)
    def tearDown(self):
        main._model = self.old_model
    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["service"], "orderspeak-speech")
    def test_transcribe_urdu_audio_contract(self):
        response = self.client.post("/transcribe", files={"file": ("sample.wav", b"fake audio bytes", "audio/wav")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], FakeSegment.text)
        self.assertEqual(response.json()["language"], "ur")
    def test_rejects_unsupported_format(self):
        response = self.client.post("/transcribe", files={"file": ("sample.txt", b"text", "text/plain")})
        self.assertEqual(response.status_code, 415)

if __name__ == "__main__":
    unittest.main()
