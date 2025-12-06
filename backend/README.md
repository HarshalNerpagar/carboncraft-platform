# CarbonCraft AI Backend

FastAPI backend for the CarbonCraft AI-powered WhatsApp/Instagram chat automation system.

## Quick Start

### 1. Setup Virtual Environment

```bash
cd backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your configuration
```

### 3. Setup PostgreSQL Database

**Option A: Local PostgreSQL**
```bash
# Install PostgreSQL (macOS)
brew install postgresql@15
brew services start postgresql@15

# Create database
createdb carboncraft

# Update .env
DATABASE_URL=postgresql+asyncpg://your_user:your_password@localhost:5432/carboncraft
```

**Option B: Supabase (Recommended for development)**
1. Create account at [supabase.com](https://supabase.com)
2. Create new project
3. Go to Settings > Database > Connection string
4. Copy the URI and update `.env`:
```
DATABASE_URL=postgresql+asyncpg://postgres:[YOUR-PASSWORD]@db.[PROJECT-REF].supabase.co:5432/postgres
```

### 4. Run Migrations

```bash
# From backend directory
alembic upgrade head

# Or use the helper script
../scripts/migrate.sh upgrade
```

### 5. Start the Server

```bash
uvicorn app.main:app --reload
```

Visit:
- API: http://localhost:8000
- Docs: http://localhost:8000/api/docs
- Health: http://localhost:8000/health

## Database Migrations

```bash
# Run all pending migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1

# Create new migration (after changing models)
alembic revision --autogenerate -m "Description of changes"

# Show migration history
alembic history

# Show current revision
alembic current
```

## Project Structure

```
backend/
├── app/
│   ├── api/              # API routes
│   │   ├── admin/        # Admin dashboard endpoints
│   │   └── webhooks/     # WhatsApp/Instagram webhooks
│   ├── core/             # Core business logic
│   │   ├── config.py     # Settings management
│   │   └── database.py   # Database connection
│   ├── integrations/     # External API clients
│   ├── models/           # SQLAlchemy models
│   ├── schemas/          # Pydantic schemas
│   ├── services/         # Business services
│   └── main.py           # FastAPI application
├── alembic/              # Database migrations
├── knowledge/            # RAG knowledge base
├── prompts/              # AI prompts
├── tests/                # Test files
├── .env.example          # Environment template
├── alembic.ini           # Alembic configuration
└── requirements.txt      # Python dependencies
```

## Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `DATABASE_URL` | PostgreSQL connection string | Yes |
| `REDIS_URL` | Redis connection string | Yes |
| `DEBUG` | Enable debug mode | No (default: false) |
| `SECRET_KEY` | JWT secret key | Yes |
| `WHATSAPP_TOKEN` | WhatsApp API token | Yes |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp phone ID | Yes |
| `WHATSAPP_VERIFY_TOKEN` | Webhook verification token | Yes |
| `CLAUDE_API_KEY` | Anthropic API key | Yes |
| `SARVAM_API_KEY` | Sarvam AI API key | Optional |

## Testing

```bash
pytest
pytest --cov=app  # With coverage
```

## Development

```bash
# Format code
black app/
isort app/

# Type checking
mypy app/
```
