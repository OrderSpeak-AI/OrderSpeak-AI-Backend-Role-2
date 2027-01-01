FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-release.txt ./
RUN python -m pip install --no-cache-dir -r requirements-release.txt && useradd --create-home --uid 10001 service
COPY database/ ./database/
COPY routers/ ./routers/
COPY models/ ./models/
COPY schemas/ ./schemas/
COPY services/ ./services/
COPY release.py shop.py retail.py channel.py inbox.py prepare_release.py ./
USER service
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn release:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
