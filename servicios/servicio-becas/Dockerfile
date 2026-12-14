FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY servicios/common/ /app/common/
COPY servicios/servicio-becas/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY servicios/servicio-becas/ /app/servicio_becas/
EXPOSE 8000
CMD ["uvicorn", "servicio_becas.main:app", "--host", "0.0.0.0", "--port", "8000"]
