FROM python:3.12-slim
WORKDIR /app
COPY sample.py .
USER 65534:65534
CMD ["python", "-c", "from sample import classify; assert classify('one') == 'valid'"]
