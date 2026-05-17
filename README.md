# Target Scheduler

A cron-like HTTP request scheduler built with FastAPI and PostgreSQL.

## Quick Start

### Prerequisites

- Docker & Docker Compose
- Or: Python 3.12+, PostgreSQL

### Using Docker Compose (Recommended)

```bash
# Start the application
docker compose up --build

# The API will be available at http://localhost:8000
# API docs at http://localhost:8000/docs
```

## API Usage

### Create a Target

```bash
curl -X POST http://localhost:8000/targets \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/health",
    "method": "GET",
    "headers": {"Authorization": "Bearer token"},
    "timeout_connect_seconds": 5,
    "timeout_read_seconds": 10,
    "timeout_total_seconds": 30
  }'
```

### Create a Schedule

```bash
# Run every 60 seconds, for 1 hour (duration_seconds)
curl -X POST http://localhost:8000/schedules \
  -H "Content-Type: application/json" \
  -d '{
    "target_id": 1,
    "interval_seconds": 60,
    "duration_seconds": 3600
  }'

# Or run indefinitely (no duration_seconds)
curl -X POST http://localhost:8000/schedules \
  -H "Content-Type: application/json" \
  -d '{
    "target_id": 1,
    "interval_seconds": 60
  }'
```

### View Runs

```bash
# List runs for a schedule
curl "http://localhost:8000/runs?schedule_id=1&page=1&limit=20"
```

## Key Design Decisions & Tradeoffs

### 1. Polling-Based Scheduler

The scheduler polls the database every 1 second to find due schedules.

| Pros | Cons |
|------|------|
| Simple implementation | ~1 second granularity |
| No external dependencies | Adds database load |
| Works with basic PostgreSQL | Can't handle sub-second schedules |

### 2. In-Process Task Dispatch

Tasks are dispatched using `asyncio.create_task()` within the same process.

| Pros | Cons |
|------|------|
| Low overhead | Single-threaded, can't use multiple cores |
| Simple operations | No backpressure mechanism |
| Easy debugging | A crash affects all tasks |

### 3. Global Concurrency Limit

A semaphore limits concurrent HTTP requests to 50 (configurable).

| Pros | Cons |
|------|------|
| Prevents overwhelming targets | Can't prioritize critical schedules |
| Simple to tune | Not per-target configurable |

### 4. At-Least-Once Semantics

The reaper loop cleans up stuck runs after 5 minutes, ensuring no run stays pending forever.

| Pros | Cons |
|------|------|
| Handles worker crashes | 5-minute delay before cleanup |
| Ensures completion | Fixed timeout |

### 5. Retry Logic

Retries on `SERVER_ERROR`, `TIMEOUT`, `CONNECTION_ERROR`. Does not retry on `CLIENT_ERROR` (4xx).

| Pros | Cons |
|------|------|
| Avoids retry storms | Fixed 2-second delay |
| Clear semantics | Not configurable per-target |

### 6. Database Schema

Four models: `Target` (what to request), `Schedule` (when to run), `Run` (execution instance), `Attempt` (HTTP attempt with retries).

| Pros | Cons |
|------|------|
| Clear separation of concerns | More complex queries |
| Enables detailed debugging | More tables to manage |

## Production Improvements

If this were a production-level service, here are the next steps:

### High Availability & Scaling
- **Read Replicas**: Add PostgreSQL read replicas for API reads
- **Horizontal Scaling**: Run multiple scheduler instances with Redis distributed lock
- **Message Queue**: Replace `asyncio.create_task()` with RabbitMQ/Redis for durable queuing
- **Connection Pooling**: Use PgBouncer to handle connection spikes

### Scheduler Precision
- **Redis Sorted Sets**: Use Redis for sub-100ms precision scheduling
- **External Job Queue**: Use Celery or Dramatiq for proper task distribution

### Reliability
- **Circuit Breaker**: Per-target circuit breaker to avoid hammering failing endpoints
- **Dead Letter Queue**: Capture failed runs for manual inspection
- **Idempotency Keys**: Prevent duplicate runs on scheduler restart

### Observability
- **Metrics**: Export Prometheus metrics (schedule frequency, success rate, latency)
- **Distributed Tracing**: Add OpenTelemetry/Jaeger
- **Structured Logging**: JSON logs for ELK/Loki aggregation
- **Alerting**: Alert on schedule stuck, high failure rate, worker saturation

### Security
- **Authentication**: Add JWT/API key auth
- **Rate Limiting**: Per-client rate limits
- **SSRF Protection**: Validate and sanitize URLs
- **Header Storage**: Header shouldn't be stored in plain text, it should be encrypted 
### API Enhancements
- **Webhooks**: Notify on run completion
- **WebSockets**: Real-time run status updates
- **Bulk API**: Bulk creation of schedules/targets

## Project Structure

```
target-scheduler/
├── app/
│   ├── main.py           # FastAPI app & lifespan
│   ├── models.py         # SQLAlchemy models
│   ├── db.py             # Database session setup
│   ├── scheduler/       # Scheduler components
│   │   ├── loop.py       # Main scheduler loop
│   │   ├── worker.py     # HTTP execution
│   │   ├── classifier.py # Error classification
│   │   └── reaper.py     # Cleanup stuck runs
│   ├── routers/         # API endpoints
│   ├── crud/            # Database operations
│   └── schemas/         # Pydantic models
├── alembic/             # Database migrations
├── docker-compose.yml   # PostgreSQL + App
├── settings.py          # Configuration
└── requirements.txt     # Python dependencies
```

## Configuration

Environment variables (see `settings.py`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | required | PostgreSQL connection string |
| `APP_ENV` | development | Environment name |
| `LOG_LEVEL` | info | Logging level |
| `scheduler_poll_interval_seconds` | 1 | How often to check for due schedules |
| `scheduler_batch_size` | 50 | Max schedules per tick |
| `max_concurrent_workers` | 50 | Max concurrent HTTP requests |
| `scheduler_reaper_interval_seconds` | 60 | How often to clean stuck runs |
| `scheduler_stuck_run_timeout_minutes` | 5 | Timeout before reaping stuck runs |
