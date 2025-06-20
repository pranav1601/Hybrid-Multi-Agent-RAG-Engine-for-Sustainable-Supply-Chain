FROM python:3.11-slim

# Set non-interactive frontend to avoid prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies with retries and better error handling
RUN apt-get update --fix-missing && \
    apt-get install -y --no-install-recommends \
    wget \
    curl \
    build-essential \
    && apt-get clean && \
    rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Try to install Chromium separately with fallback
RUN apt-get update && \
    (apt-get install -y --no-install-recommends chromium chromium-driver || \
     apt-get install -y --no-install-recommends chromium-browser chromium-chromedriver || \
     echo "Chromium installation failed, continuing without browser support") && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

WORKDIR /app

# Copy and install requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create directories
RUN mkdir -p kg_indices logs downloads /app/downloads

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]