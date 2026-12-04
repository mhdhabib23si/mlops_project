FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
ARG PYTORCH_VARIANT=cpu
RUN pip install --no-cache-dir -r requirements.txt \
    --extra-index-url "https://download.pytorch.org/whl/${PYTORCH_VARIANT}" \
    "torch==2.6.0+${PYTORCH_VARIANT}"

COPY . .
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
