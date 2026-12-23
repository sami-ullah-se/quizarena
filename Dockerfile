# Stage 1: install the packages into a virtual environment.
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/venv/bin:$PATH"
WORKDIR /srv
RUN python -m venv /venv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: tests. Jenkins runs this stage with docker-compose.test.yml.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY app ./app
COPY tests ./tests
CMD ["pytest", "-v", "-p", "no:cacheprovider", "--junitxml=/tmp/results.xml"]

# Stage 3: the production image. No test tools, no root user.
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/venv/bin:$PATH"
WORKDIR /srv
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin quiz
COPY --from=base /venv /venv
COPY app ./app
USER 10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
