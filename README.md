# Aparo Apartment Booking API

FastAPI backend for apartment management, multi-filter search, JWT-authenticated bookings, AI-assisted chat booking, and MCP agent workflows, backed by SQLAlchemy and PostgreSQL (Neon).


- **Live API:** https://aparo-apartment-booking-api.onrender.com
- **Swagger Docs:** https://aparo-apartment-booking-api.onrender.com/docs

## Key Features

- **Authentication:** User registration and Bearer/JWT token login.
- **Apartment CRUD:** Create and manage apartment listings.
- **Filtered Search:** Query apartments by `q` and `location`, with optional filters (`bhk`, `floor`, `min_rent`, `max_rent`, `limit`).
- **AI Chat Booking:** Conversational apartment booking flow with confirmation output.
- **Availability Locking:** Marks an apartment's is_active flag as false upon booking to prevent double-booking.
- **Booking History:** Fetch persisted user bookings.
- **Database Reliability:** PostgreSQL connection pooling with `pool_pre_ping=True` to avoid stale connections.
- **Dual Booking Support:** Supports both AI-assisted chat booking and standard manual/REST booking flows.
- **RAG-Powered Knowledge Base:** System documentation is provided as a chunked PDF so the AI can answer questions about it.

## End-to-End Flow

```mermaid
flowchart LR
    A[1. Register] --> B[2. Login & Token]
    B --> C[3. Add Apartment]
    C --> D[4. Search Apartments]
    D --> E[5. AI Chat Booking]
    E --> F[6. Booking History]
```

## Project Structure

Core REST endpoints stay decoupled from the AI orchestration layer (agent helpers and MCP tool server).

```text
.
├── assets/
│   └── screenshots/
|       ├── All-routes.jpeg
│       ├── Registration-input.jpeg
│       ├── Registration-output.jpeg
│       ├── Login-input.jpeg
│       ├── login-output-token-response.jpg
│       ├── Apartment-add-input.jpeg
│       ├── Apartment-created-output.jpeg
│       ├── Apartment-search-input.jpeg
│       ├── Search-output.jpeg
│       ├── Ai-chat-booking.jpeg
│       ├── Booking-confirm-response-from-Ai.jpeg
│       └── Get-booking-history.jpeg
├── app.py
├── README.md
├── mcp_server.py
├── agent_helper.py
└── ...
```

## Setup & Run Locally

1. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows (PowerShell)
   .venv\Scripts\Activate.ps1
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   Create a `.env` file in the root directory (do not commit secrets):
   ```env
   DB_URL=postgresql://<user>:<password>@<host>/<dbname>?sslmode=require
   KEY=replace-with-a-strong-secret
   ALGO=HS256
   API_KEY=replace-with-your-gemini-api-key

4. **Run the server**
   ```bash
   uvicorn app:app --reload --host 127.0.0.1 --port 8000
   ```
   OpenAPI docs (if enabled): `http://127.0.0.1:8000/docs`

## Endpoints Overview

<details>
<summary>View All API Routes Screenshot</summary>

![All API Routes](assets/screenshots/All-routes.jpeg)

</details>

## API Walkthrough & Screenshots

### 1. Authentication
| Step | Request | Response |
| :--- | :--- | :--- |
| **Register** | ![Registration Input](assets/screenshots/Registration-input.jpeg) | ![Registration Output](assets/screenshots/Registration-output.jpeg) |
| **Login** | ![Login Input](assets/screenshots/Login-input.jpeg) | ![Login Output Token Response](assets/screenshots/login-output-token-response.jpg) |

### 2. Apartment Management & Search
| Step | Request / Parameters | Response |
| :--- | :--- | :--- |
| **Add Apartment** | ![Apartment Add Input](assets/screenshots/Apartment-add-input.jpeg) | ![Apartment Created Output](assets/screenshots/Apartment-created-output.jpeg) |
| **Search Apartments** | ![Apartment Search Input](assets/screenshots/Apartment-search-input.jpeg) | ![Search Output](assets/screenshots/Search-output.jpeg) |

*Sample search uses `q` and `location`; additional optional filters include `bhk`, `floor`, `min_rent`, `max_rent`, and `limit`.*

### 3. AI Chat Booking & History
| Step | Request | Response |
| :--- | :--- | :--- |
| **AI Chat Booking** | ![AI Chat Booking](assets/screenshots/Ai-chat-booking.jpeg) | ![Booking Confirm Response From AI](assets/screenshots/Booking-confirm-response-from-Ai.jpeg) |
| **Booking History** | — | ![Get Booking History](assets/screenshots/Get-booking-history.jpeg) |

## Security & Privacy
- Real PII/emails are replaced with sample data in documentation screenshots.
- JWT/Bearer tokens are redacted, and `.env` / secrets are excluded from version control.

