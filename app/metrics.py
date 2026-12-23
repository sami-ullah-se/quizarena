"""Prometheus counters and latencies, served at GET /metrics."""
import time

from prometheus_client import Counter, Histogram

REQUESTS = Counter("quizarena_http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram("quizarena_http_request_duration_seconds", "Request duration", ["route"])
ROOMS = Counter("quizarena_rooms_created_total", "Rooms created")
ANSWERS = Counter("quizarena_answers_total", "Answers submitted", ["result"])
QUESTIONS_ADDED = Counter("quizarena_questions_added_total", "Questions added", ["source"])

SKIP = {"/metrics", "/healthz", "/livez"}


async def measure(request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    # The route template (/api/rooms/{code}) keeps the number of series small.
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if route not in SKIP:
        REQUESTS.labels(request.method, route, response.status_code).inc()
        LATENCY.labels(route).observe(time.perf_counter() - started)
    return response
