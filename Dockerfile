FROM python:3.12-slim
WORKDIR /app
COPY sample.py .
USER 65534:65534
CMD ["python", "-c", "raise SystemExit(1)"]
