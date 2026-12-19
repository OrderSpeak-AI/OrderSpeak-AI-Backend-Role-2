# OrderSpeak AI Chatbot Assistant

OrderSpeak helps Pakistani grocery retailers turn a message into a wholesale order. A shopkeeper can ask for last week’s order with twice as much oil, check the new bill and confirm it before any demo stock is reserved.

This hackathon prototype supports a small set of English, Roman Urdu and Urdu requests. The browser demo runs offline with nine sample products, one retailer and a previous order.

## Send a voice note

1. Extract the repository and open **voice.html** in Chrome or Edge. The **Voice orders & inbox** link in the text chat opens the same screen.
2. Select **Tap to record** and allow microphone access. Say “Do carton Dalda oil aur paanch packet cheeni bhej dein.” You can also select **Upload audio**.
3. Select **Stop recording**, play the preview and choose **Send voice note**.
4. Open **Distributor inbox**. Play or download the received clip. Use **Delete** to remove the note from both views.

Live recordings stop at one minute. Audio files can be up to 10 MB. Recording, playback and sending require no AI key. A voice note is a request for review and does not confirm a purchase.

| How you open it | Where the recording goes |
| --- | --- |
| Open `voice.html` directly | The demo inbox in that browser’s IndexedDB. Use the same browser and profile. |
| Run `node server.js` and open [Voice orders](http://127.0.0.1:8787/voice.html) | The local server stores audio in `.orderspeak-demo/voice-notes` under your home directory, outside the repository. Both views use this inbox. |

Use a full browser tab and, for hosted use, HTTPS. Microphone permissions may be blocked in embedded previews. Use sample recordings only. The local server is a single-user demo without authentication. It should stay on the local machine. Voice notes remain until deleted. Resetting the text demo does not delete them.

## Try text ordering in a browser

1. Choose **Code → Download ZIP** on GitHub and extract the folder.
2. Open `index.html` in Chrome or Edge. Keep the JavaScript files in the same folder.
3. Send `2 cartons Dalda oil aur 5 packets cheeni`. Choose **Dalda Cooking Oil · 1 L** when asked.
4. Check the total of **PKR 7,870**, select **Confirm order**, then download the PDF invoice.

Use **Reset demo** between scenarios to restore the original prices, stock and order history. Reloading the offline page also resets the session.

| Message | Expected behavior |
| --- | --- |
| `Pichlay haftay wala order bhej dein, bas oil double kar dein` | Copies the sample order, increases the oil from two cartons to four and shows PKR 17,780. The earlier invoice stays unchanged. |
| `10 cartons Pepsi 1.5L bhej dein` | Offers the six cartons in stock and waits for approval. |
| `Aaj Dalda oil ka kya rate hai?` | Shows both oil variants, prices and stock. |
| `2 cartons Pepsi` | Asks which bottle size to use. |
| `5 packets sugar aur 2 cartons XYZ` | Keeps the sugar and asks about the unknown item before confirmation. |

## Run the local server

Use Node.js 22 or newer. The project uses built-in Node modules.

```sh
git clone https://github.com/AyeshaJalil/orderspeak-ai.git
cd orderspeak-ai
node server.js
```

Open [the local demo](http://127.0.0.1:8787). The browser and server share the same ordering logic in `engine.js`. The local server keeps a single demo session in memory. Restarting it clears changes.

### Voice-to-order backend (local Whisper, no API key required)

The voice page now sends a recording through this pipeline when opened from the Node server:

`Microphone / audio upload → voice-note storage → speech-to-text → transcript → product extraction → chatbot clarification → order draft`

Audio remains saved in the distributor inbox for playback and download. The order engine never lets speech recognition invent catalogue IDs, prices or stock. Ambiguous oil variants and missing units are sent to the clarification workflow; the retailer must review and confirm the draft.

### Start on Windows

1. Open PowerShell in the project folder.
2. Start the local Urdu speech service:

```powershell
.\start-backend.ps1
```

3. Wait until Uvicorn reports that it is listening on `127.0.0.1:8000`. On first use, faster-whisper downloads the selected model (`small`) into `backend/models`; this needs an internet connection and may take a few minutes.
4. Open a second PowerShell window in the project folder and run:

```powershell
node server.js
```

5. Open `http://127.0.0.1:8787/voice.html`, record or upload Urdu audio, listen to the preview, then press **Send voice note**. The transcript and generated order draft/clarification appear in the retailer view. The audio is also retained in the distributor inbox.

You can alternatively run `start-orderspeak.ps1` to open both services and the voice page. The backend defaults to CPU `int8` and the multilingual `small` model. Configure `WHISPER_MODEL`, `WHISPER_DEVICE` or `WHISPER_COMPUTE_TYPE` to change this. The backend health endpoint is `http://127.0.0.1:8000/health` and its API docs are at `http://127.0.0.1:8000/docs`.

### Optional Groq integration

Copy `.env.example` to `.env` and set `GROQ_API_KEY` locally. `GROQ_VOICE_MODEL` can select the Groq transcription model; `GROQ_CHAT_MODEL` enables optional model-assisted extraction for requests the local catalogue parser cannot confidently understand. If a Groq key is present, Groq is used for transcription; otherwise the local Whisper service is used. Keep API keys private and use sample orders for testing.

Opening `voice.html` directly from disk keeps audio in browser IndexedDB and does not run server-side transcription. Use the Node-served URL above for the complete pipeline.

## Run the tests

```sh
python -m unittest discover -s backend -p "test_*.py"
node --test engine.test.js ui.smoke.test.js voice.test.mjs server.integration.test.mjs
```

The tests cover product clarification, repeat orders, combined stock checks, order totals, draft cancellation, duplicate confirmations and PDF generation. The interface smoke test uses a simulated document. Voice tests simulate microphone capture, note storage, playback, and the send-to-transcription request. The FastAPI tests exercise the speech API contract with a stub model. The server integration test uses a mock speech service to verify that a transcript reaches the product parser and clarification API.

## Local voice API

Use `GET /api/voice-notes` to list messages. A note uses a random 32-character lowercase hexadecimal ID. Send its audio bytes with `PUT /api/voice-notes/{id}`, an audio Content-Type and the `X-OrderSpeak: voice-v1` header. Reusing the same ID and content returns the existing receipt. `GET` on a note supports byte ranges. `DELETE` on a note requires the same custom header. Audio stays outside the public repository.

## Local API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/config` | Check whether text extraction and transcription are configured. |
| GET | `/api/state` | Read the current catalogue, conversation, draft and history. |
| POST | `/api/chat/message` | Submit a message such as `{"text":"2 cartons Dalda oil"}`. |
| POST | `/api/chat/action` | Submit an action such as `{"type":"confirm","version":4}`. Use the latest draft version from the server. |
| POST | `/api/chat/voice` | Send audio bytes with Content-Type and X-Filename headers to receive a transcript. |
| POST | `/api/reset` | Restore the sample session. |

## Prototype boundaries

The prices, quantities, customer and invoices are illustrative. Review every draft because the local vocabulary is limited. The server binds to the local machine for a single demo retailer. Keep it local until authentication, access controls, durable storage and transactional inventory updates are in place. This version has no live WhatsApp connection, distributor dashboard, order fulfillment or payment collection.
