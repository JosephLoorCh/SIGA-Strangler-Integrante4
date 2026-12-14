FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY toxiproxy/init.py /app/init.py
ENTRYPOINT ["python", "/app/init.py"]
