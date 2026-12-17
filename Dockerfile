FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app
RUN groupadd -r frostgrid && useradd -r -g frostgrid frostgrid
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=frostgrid:frostgrid app ./app
USER frostgrid
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
