# The runtime has no third-party dependencies: this image is Python plus the app.
# The harness mounts the candidate data read-only and speaks JSON lines on
# stdin/stdout, so there is nothing to install and nothing to configure.
FROM python:3.12.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY app ./app

RUN useradd --create-home --uid 10001 interviewer \
    && chown -R interviewer:interviewer /app
USER interviewer

ENTRYPOINT ["python", "app/copilot.py"]
