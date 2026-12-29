# The runtime needs Python, git and the app. git reads the repository history
# and authorship that the evidence is built from. The harness mounts the
# candidate data read-only and speaks JSON lines on stdin/stdout.
FROM python:3.12.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory '*'

WORKDIR /app
COPY app ./app

RUN useradd --create-home --uid 10001 interviewer \
    && chown -R interviewer:interviewer /app
USER interviewer

ENTRYPOINT ["python", "app/copilot.py"]
