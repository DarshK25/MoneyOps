# Voice Service Dockerfile - Python LiveKit Agent
FROM python:3.11-slim
WORKDIR /app

# Constrain native heap arenas and ONNX/OpenMP worker threads for 512MB containers
ENV PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    ORT_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8003
CMD ["python", "start_services.py", "start"]
