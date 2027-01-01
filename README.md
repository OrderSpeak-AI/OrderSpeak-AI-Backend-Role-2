> For the integrated distributor dashboard, see backend/RELEASE.md. The service entry point is release:app from backend/. The original Node and main.py prototype instructions below are for local development only.

# OrderSpeak AI — Voice-to-Order Management System

OrderSpeak AI helps Pakistani grocery retailers place wholesale orders through text messages and voice notes. A shopkeeper can request products in English, Roman Urdu or Urdu, review prices and availability, clarify ambiguous items, and confirm an order before stock is reserved.

The project combines a browser-based ordering prototype, a local Urdu speech-to-text service, a FastAPI backend connected to Supabase PostgreSQL, and distributor dashboard APIs.

This is a hackathon prototype designed to demonstrate the complete ordering workflow, from retailer messages to distributor order management.

---

# 1. Project Features

## Retailer Ordering

- Submit wholesale orders through text messages.
- Record or upload voice notes.
- Transcribe Urdu and multilingual audio using Faster-Whisper.
- Extract product names, quantities, units and product variants.
- Match requested products against the product catalogue.
- Check current prices and available stock.
- Ask clarification questions for ambiguous or unavailable products.
- Generate order drafts for retailer review.
- Confirm orders before stock is reserved.
- Repeat previously confirmed orders.
- Generate PDF invoices in the browser prototype.

## Distributor Dashboard

- View dashboard summary and order statistics.
- View and search customers.
- View and search products.
- Filter products by low-stock status.
- Update product prices and stock.
- Import products through CSV.
- View and manage orders.
- Filter orders by customer and status.
- View order details and invoice information.
- Confirm, cancel, repeat and fulfil orders through backend APIs.
- View retailer conversations and messages.
- Retrieve draft orders associated with conversations.
- Send staff replies through the conversation API.

## Backend

- FastAPI REST APIs.
- SQLAlchemy ORM.
- Supabase PostgreSQL database connection.
- Product and customer management.
- Order creation and item management.
- Inventory reservation and release.
- Conversation and message management.
- Dashboard summary statistics.
- Supabase authentication endpoint for staff identity.

---

# 2. Project Architecture

The project contains multiple components:

| Component | Technology | Responsibility |
|---|---|---|
| Browser prototype | HTML, CSS, JavaScript | Retailer ordering interface |
| Local demo server | Node.js | Text and voice demo workflows |
| Speech service | FastAPI, Faster-Whisper | Audio transcription |
| Backend APIs | FastAPI, SQLAlchemy | Business logic and REST APIs |
| Database | Supabase PostgreSQL | Persistent application data |
| Dashboard | Nuxt 3, Vue 3, TypeScript | Distributor dashboard |
| Authentication | Supabase Auth | Staff authentication |

### Voice-to-order workflow

```text
Retailer
   |
   v
Voice Recording / Text Message
   |
   v
Node.js Demo Server / Backend Integration
   |
   v
Speech-to-Text (Faster-Whisper)
   |
   v
Transcript
   |
   v
Product Extraction and Matching
   |
   v
Catalogue and Stock Validation
   |
   v
Clarification (if required)
   |
   v
Order Draft
   |
   v
Retailer Reviews and Confirms
   |
   v
Inventory Reservation
   |
   v
Order Confirmation
   |
   v
Distributor Dashboard
```

The order workflow does not automatically confirm purchases based on speech recognition. Retailers must review and confirm their orders.

---

# 3. Repository Structure

The project contains the following main components:

```text
OrderSpeak-AI/
│
├── backend/
│   ├── database/
│   │   └── connection.py
│   │
│   ├── models/
│   │   ├── base.py
│   │   ├── profile.py
│   │   ├── product.py
│   │   ├── order.py
│   │   ├── order_item.py
│   │   ├── conversation.py
│   │   └── message.py
│   │
│   ├── schemas/
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── order.py
│   │   └── order_item.py
│   │
│   ├── routers/
│   │   ├── me.py
│   │   ├── dashboard.py
│   │   ├── customers.py
│   │   ├── products.py
│   │   ├── orders.py
│   │   └── conversations.py
│   │
│   ├── main.py
│   ├── pyproject.toml
│   └── .env
│
├── index.html
├── voice.html
├── engine.js
├── server.js
├── start-backend.ps1
├── start-orderspeak.ps1
└── README.md
```

Other files, tests and frontend assets may also be present.

---

# 4. Run the Browser Prototype

The browser prototype supports text-based ordering and voice recording.

## Try text ordering

1. Download or clone the repository.
2. Extract the project.
3. Open `index.html` in Chrome or Edge.
4. Send a message such as:

```text
2 cartons Dalda oil aur 5 packets cheeni
```

5. Select the correct product when asked.
6. Review the order total.
7. Select Confirm order.
8. Download the generated PDF invoice.

Use Reset demo between scenarios to restore the original prices, stock and order history.

## Expected scenarios

| Message | Expected behavior |
|---|---|
| `Pichlay haftay wala order bhej dein, bas oil double kar dein` | Copies the sample order and doubles the oil quantity. |
| `10 cartons Pepsi 1.5L bhej dein` | Checks stock and offers available quantities. |
| `Aaj Dalda oil ka kya rate hai?` | Displays product variants, prices and stock. |
| `2 cartons Pepsi` | Asks which bottle size is required. |
| `5 packets sugar aur 2 cartons XYZ` | Keeps the known product and asks about the unknown item. |

---

# 5. Voice Recording and Transcription

The voice interface allows retailers to record or upload audio messages.

## Send a voice note

1. Open `voice.html` in Chrome or Edge.
2. Select Tap to record and allow microphone access.
3. Speak your order in Urdu, Roman Urdu or English.
4. Select Stop recording.
5. Preview the recording.
6. Select Send voice note.
7. Open Distributor inbox to view and play the received audio.

Live recordings stop at one minute. Audio uploads can be up to 10 MB.

A voice note is a request for review, not an automatically confirmed purchase.

## Voice storage

| How you open it | Where the recording goes |
|---|---|
| Open `voice.html` directly | Browser IndexedDB |
| Run `node server.js` | Local server storage under `.orderspeak-demo/voice-notes` in the user's home directory |

Use the same browser and profile when working with browser-based IndexedDB storage.

For hosted use, HTTPS is required for microphone access.

---

# 6. Run the Local Node.js Server

Install Node.js 22 or newer.

Clone the repository:

```bash
git clone https://github.com/OrderSpeak-AI/OrderSpeak-AI-Chatbot-Assistant.git
```

Navigate into the project:

```bash
cd OrderSpeak-AI-Chatbot-Assistant
```

Start the server:

```bash
node server.js
```

Open:

http://127.0.0.1:8787

The browser and server share the ordering logic in `engine.js`.

The local server keeps a single demo session in memory. Restarting it clears the session changes.

---

# 7. Voice-to-Order Backend — Faster-Whisper

The voice service uses Faster-Whisper for local speech recognition without requiring a paid transcription API key.

## Windows setup

Open PowerShell in the project directory.

Start the speech backend:

```powershell
.\start-backend.ps1
```

Wait until Uvicorn reports that it is listening on:

```text
http://127.0.0.1:8000
```

On first use, Faster-Whisper downloads the selected model. This requires an internet connection and may take a few minutes.

Open a second PowerShell window and run:

```powershell
node server.js
```

Open the voice interface:

http://127.0.0.1:8787/voice.html

Record or upload an Urdu audio message and select Send voice note.

The transcription and generated order draft or clarification appear in the retailer interface. The audio is also retained in the distributor inbox.

Alternatively, use:

```powershell
.\start-orderspeak.ps1
```

This script can start both services and open the voice page.

## Whisper configuration

The default configuration is:

```env
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
```

These values can be changed according to available system resources.

## Speech API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Check speech service health. |
| POST | `/transcribe` | Transcribe uploaded audio. |

API documentation:

http://127.0.0.1:8000/docs

---

# 8. FastAPI Backend Setup

The FastAPI backend provides persistent database-backed APIs for products, customers, orders, conversations and dashboard functionality.

## Requirements

- Python 3.12 or newer
- uv
- Supabase project
- PostgreSQL connection credentials

## Install dependencies

Navigate to the backend directory:

```powershell
cd backend
```

Install dependencies:

```powershell
uv sync
```

## Environment configuration

Create a `.env` file inside the `backend` directory.

Configure the following environment variables:

```env
DB_HOST=your_supabase_database_host
DB_PORT=5432
DB_NAME=postgres
DB_USER=your_database_user
DB_PASSWORD=
DB_SSLMODE=require

SUPABASE_URL=your_supabase_project_url
SUPABASE_ANON_KEY=
```

Use the PostgreSQL database password, not your Supabase account login password.

Use the Supabase Session Pooler connection details if your environment requires it.

Never commit `.env` files, database passwords, access tokens or API keys to GitHub.

## Start the backend

From the `backend` directory:

```powershell
uv run uvicorn main:app --reload
```

The backend will be available at:

http://127.0.0.1:8000

Open Swagger documentation:

http://127.0.0.1:8000/docs

---

# 9. Supabase Database

The backend uses SQLAlchemy to communicate directly with the Supabase PostgreSQL database.

The application uses the existing database schema rather than introducing separate customer or product tables.

Main database tables:

| Table | Purpose |
|---|---|
| `profiles` | Retailer and staff profiles |
| `products` | Product catalogue and inventory |
| `product_aliases` | Alternative product names |
| `conversations` | Retailer conversations |
| `messages` | Text, audio and system messages |
| `orders` | Order records and order status |
| `order_items` | Products and quantities associated with orders |
| `inventory_movements` | Inventory reservation and release history |

Important database rules:

- Retailer information is stored in `profiles`.
- Product stock is tracked using `available_units`.
- Carton quantities are converted using `units_per_carton`.
- Orders maintain product and price snapshots.
- Inventory is reserved when an order is confirmed, not when a draft is created.
- Cancelled confirmed orders release their reserved inventory.
- Repeated orders create new drafts rather than automatically confirming purchases.

---

# 10. Backend API Documentation

All APIs are available through the FastAPI Swagger interface.

The backend currently exposes the following endpoints.

## Authentication

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/me` | Retrieve the authenticated staff profile. |
| GET | `/api/v1/me` | Retrieve the authenticated staff profile using the frontend-compatible versioned path. |

The `/me` endpoint verifies the Supabase access token and retrieves the corresponding staff profile.

Supported role mappings:

| Database role | Frontend role |
|---|---|
| `clerk` | `order_clerk` |
| `manager` | `inventory_manager` |

## Dashboard APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/dashboard/summary` | Retrieve dashboard statistics and inventory counts. |

The summary includes:

- Total orders by status.
- Total retailers.
- Active products.
- Low-stock products.
- Out-of-stock products.

The low-stock threshold is currently 5 units.

## Product APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/products/` | Retrieve products with search, low-stock filtering and pagination. |
| GET | `/api/products/{product_id}` | Retrieve a product by ID. |
| PATCH | `/api/products/{product_id}` | Update product prices and stock. |
| POST | `/api/products/import` | Import products using CSV. |

Product listing supports:

- `search`
- `isLowStock`
- `page`
- `pageSize`

Example:

```http
GET /api/products/?search=oil&isLowStock=true&page=1&pageSize=10
```

The response contains pagination information and an `items` array.

## Customer APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/customers/` | Retrieve retailers with search and pagination. |
| GET | `/api/customers/{customer_id}` | Retrieve a retailer by ID. |

Customer search supports retailer name and shop name.

Customer data follows the existing `profiles` database schema.

## Order APIs

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/orders/` | Create a draft order. |
| GET | `/api/orders/` | Retrieve orders with filters and pagination. |
| GET | `/api/orders/{order_id}` | Retrieve order details. |
| POST | `/api/orders/{order_id}/items` | Add an item to a draft order. |
| PATCH | `/api/orders/{order_id}/items/{item_id}` | Update a draft order item. |
| DELETE | `/api/orders/{order_id}/items/{item_id}` | Remove an item from a draft order. |
| POST | `/api/orders/{order_id}/confirm` | Confirm an order and reserve inventory. |
| POST | `/api/orders/{order_id}/cancel` | Cancel an order and release reserved inventory when applicable. |
| POST | `/api/orders/{order_id}/repeat` | Create a new draft based on a previous order. |
| POST | `/api/orders/{order_id}/fulfil` | Mark a confirmed order as fulfilled. |
| GET | `/api/orders/{order_id}/invoice` | Retrieve invoice information for confirmed or fulfilled orders. |

Order listing supports:

- `page`
- `pageSize`
- `search`
- `customerId`
- `status`

### Order business rules

- Draft orders do not reserve stock.
- Unit and carton quantities are calculated using product configuration.
- Current product prices are checked again during confirmation.
- Stock availability is revalidated during confirmation.
- If prices or stock change, the updated quote is returned for retailer approval.
- Inventory reservation is recorded through inventory movements.
- Cancelling a confirmed, unfulfilled order releases reserved stock.
- Fulfilled orders cannot be cancelled through the current cancellation workflow.
- Repeated orders create new drafts with current prices and stock availability.

## Conversation APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/conversations/` | Retrieve recent conversations. |
| GET | `/api/conversations/{conversation_id}/messages` | Retrieve conversation messages. |
| POST | `/api/conversations/{conversation_id}/messages` | Send a staff reply. |
| GET | `/api/conversations/{conversation_id}/draft` | Retrieve the latest active draft order. |

Conversation message retrieval supports the optional `since` query parameter.

Staff replies support an optional `client_message_id` for duplicate-request protection.

The conversation listing supports a `limit` parameter, with a default of 50 and a maximum of 100.

**Note:** The conversation read-status endpoint is not yet included in this implementation. The database currently requires a read-status schema change before this functionality can be completed.

---

# 11. Local API — Node.js Demo Server

The local demo server also exposes the following endpoints.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/config` | Check text extraction and transcription configuration. |
| GET | `/api/state` | Retrieve current catalogue, conversation, draft and history. |
| POST | `/api/chat/message` | Submit a text ordering message. |
| POST | `/api/chat/action` | Submit an order action such as confirmation. |
| POST | `/api/chat/voice` | Submit audio for transcription. |
| POST | `/api/reset` | Restore the sample session. |

Example text message:

```json
{
  "text": "2 cartons Dalda oil"
}
```

Example confirmation action:

```json
{
  "type": "confirm",
  "version": 4
}
```

Use the latest draft version returned by the server.

---

# 12. Local Voice API

The Node.js voice-note server supports:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/voice-notes` | List stored voice notes. |
| PUT | `/api/voice-notes/{id}` | Upload audio bytes. |
| GET | `/api/voice-notes/{id}` | Retrieve audio, including byte-range requests. |
| DELETE | `/api/voice-notes/{id}` | Delete a stored voice note. |

Voice uploads use:

- Audio Content-Type.
- `X-OrderSpeak: voice-v1` header.
- A random 32-character lowercase hexadecimal note ID.

Audio files are stored outside the public repository.

---

# 13. Optional Groq Integration

Groq integration is optional.

Copy `.env.example` to `.env` if provided by the prototype and configure:

```env
GROQ_API_KEY=
```

Optional model settings:

```env
GROQ_VOICE_MODEL=your_transcription_model
GROQ_CHAT_MODEL=your_chat_model
```

When a Groq key is configured, Groq can be used for transcription and optional model-assisted extraction.

Without a Groq key, the local Whisper service is used for transcription.

Keep API keys private.

---

# 14. Running Tests

## Python tests

```bash
python -m unittest discover -s backend -p "test_*.py"
```

## Node.js tests

```bash
node --test engine.test.js ui.smoke.test.js voice.test.mjs server.integration.test.mjs
```

The tests cover:

- Product clarification.
- Repeat orders.
- Combined stock checks.
- Order totals.
- Draft cancellation.
- Duplicate confirmations.
- PDF invoice generation.
- Voice recording and storage.
- Playback and transcription requests.
- Speech API contract.
- Transcript processing and clarification workflow.

Run tests from the appropriate project directory.

---

# 15. Frontend Integration

The distributor dashboard is built using:

- Nuxt 3
- Vue 3
- TypeScript
- Nuxt UI
- Tailwind CSS
- Pinia
- Supabase Auth

Frontend repository:

https://github.com/OrderSpeak-AI/orderspeak-frontend

Dashboard:

https://orderspeak-dashboard.netlify.app/

The frontend supports mock and live API modes.

Relevant frontend configuration:

```env
NUXT_PUBLIC_API_MODE=live
NUXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

The frontend should send the Supabase access token in the Authorization header when calling authenticated endpoints.

**Integration note:** The current backend has both versioned and unversioned routes. The `/me` endpoint supports `/api/v1/me`, while the other backend routes currently use their documented paths above. Align the frontend API base URL and backend route prefixes before connecting all endpoints.

---

# 16. Security and Prototype Limitations

This project is a hackathon prototype and is not yet production-ready.

Important remaining work includes:

- Applying Supabase authentication to all protected backend endpoints.
- Implementing role-based authorization for staff operations.
- Ensuring users can only access resources they are permitted to access.
- Completing conversation read-status functionality.
- Aligning frontend and backend API route prefixes.
- Completing end-to-end frontend/backend integration.
- Reviewing database permissions and Supabase Row Level Security policies.
- Adding production-grade logging and error handling.

The `/me` endpoint includes Supabase token verification. The remaining API routes must also be protected before deployment with real customer data.

The local Node.js demo server is a single-user prototype without authentication and should remain local.

---

# 17. Prototype Boundaries

The browser demo uses illustrative products, prices, stock quantities and customer information.

The local speech and ordering prototype has limited vocabulary and should be tested with sample orders.

Speech recognition may produce incorrect transcripts. Always review product names, quantities, variants and totals before confirming an order.

The demo does not represent a complete production wholesale ordering system.

The project is intended to demonstrate the core workflow and provide a foundation for future WhatsApp-based ordering and distributor management.

---

# 18. Future Improvements

Potential future improvements include:

- WhatsApp Cloud API integration.
- Automated retailer order processing through WhatsApp.
- More accurate Urdu and Roman Urdu product extraction.
- Real-time dashboard updates.
- Advanced staff permissions.
- Per-user conversation read receipts.
- Production-grade authentication and authorization.
- Improved invoice generation and sharing.
- Order notifications and delivery tracking.
- Multi-distributor support.

---

**OrderSpeak AI — Making wholesale ordering easier through voice and conversational interfaces.**