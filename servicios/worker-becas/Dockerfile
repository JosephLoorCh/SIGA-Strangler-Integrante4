FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY servicios/common/ /app/common/
COPY servicios/worker-becas/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY servicios/worker-becas/ /app/worker_becas/
EXPOSE 8000
CMD ["uvicorn", "worker_becas.main:app", "--host", "0.0.0.0", "--port", "8000"]
