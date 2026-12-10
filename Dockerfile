FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# CPU-only PyTorch keeps the image far smaller than the default CUDA build.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
RUN mkdir -p data books
# Persist /app/data (index + SQLite) and /app/books (PDFs) with volumes.
VOLUME ["/app/data", "/app/books"]
ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
# One worker + threads: the FAISS index and embedding model live in process memory.
CMD ["sh", "-c", "gunicorn -w 1 --threads 8 -t 180 -b 0.0.0.0:${PORT} run:app"]
