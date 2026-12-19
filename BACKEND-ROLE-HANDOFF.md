# Backend Developer 2 — AI and Chatbot Handoff

## Delivered scope

| Assigned responsibility | Implementation in this project | Verification |
|---|---|---|
| Voice upload and speech-to-text | Browser audio is uploaded to the Node voice API. The Node API uses Groq Whisper when configured, otherwise forwards audio to the local FastAPI + faster-whisper Urdu service. | `server.integration.test.mjs` verifies the Node-to-speech-service contract with a mock service. |
| AI product extraction | The transcript is passed through the existing catalogue-constrained order parser. Optional Groq chat extraction can propose catalogue IDs; proposals are validated by the order engine. Urdu ASR variants for Dalda, carton, packet and five are included. | Urdu transcript regression test checks item IDs, quantities, units and expected total. |
| Chatbot and conversation APIs | Existing `/api/chat/message`, `/api/chat/action`, `/api/state` and `/api/config` are retained. `/api/chat/voice` now returns both transcript and the order-engine response. | Integration test calls voice and action APIs end to end. |
| Audio storage and playback | Voice notes remain stored in the existing local inbox outside the repository. The retailer and distributor views retain playback, download and delete. | Existing voice tests verify byte-exact storage, retrieval, range playback and deletion. |
| Order clarification workflow | Ambiguous oil variants remain unresolved until the retailer selects one. Missing quantities/units, unknown catalogue products and stock shortages are handled by the order engine. Voice processing never confirms an order automatically. | Existing clarification, stock, cancellation and confirmation tests plus the Urdu voice regression test. |

## Local architecture

`Browser microphone / file upload → Node.js /api/chat/voice → Groq Whisper OR FastAPI faster-whisper → transcript → processText() → engine.js → clarification/order draft`

The audio note is saved separately in `.orderspeak-demo/voice-notes` under the current user's home directory. This is a local single-retailer demo, not production multi-user storage.

## Windows setup

1. Open PowerShell in the extracted project directory.
2. Run `.\start-backend.ps1` and wait for Uvicorn at `http://127.0.0.1:8000`.
3. Open a second PowerShell window in the same directory and run `node server.js`.
4. Open `http://127.0.0.1:8787/voice.html`.
5. Record or upload audio, review the preview, and press **Send voice note**. Review the displayed transcript and order draft/clarification before confirming in the order chat.

The first local Whisper transcription downloads the multilingual `small` model to `backend/models`. Internet is required for this initial download. The model then runs locally on CPU (`int8` by default). No Groq API key is required for local speech-to-text.

Optional Groq settings are in `.env.example`. `GROQ_API_KEY` enables Groq transcription; `GROQ_CHAT_MODEL` enables optional model-assisted extraction. Never commit a real key.

## Automated verification

Run from the project directory:

```powershell
node --check server.js
node --check engine.js
python -m py_compile backend/main.py
python -m unittest discover -s backend -p "test_*.py"
node --test engine.test.js ui.smoke.test.js voice.test.mjs server.integration.test.mjs
```

Latest verification in this delivery: **21 tests passed, 0 failed**. The server integration test uses a mock speech service to verify the request/response contract. A real microphone recording and first-time Whisper model download still need to be tested on the target Windows laptop.

## Important boundaries

- The order engine remains the source of truth for product IDs, prices, stock, totals and confirmation.
- An ambiguous Dalda oil phrase requires a human variant selection; the system does not guess D001 vs D002.
- Audio transcription is not guaranteed to be perfect. The transcript and draft must be reviewed.
- The local server is loopback-only and intended for a demo. Authentication, multi-user authorization, durable transactional inventory and hosted deployment are outside this prototype's current scope.
