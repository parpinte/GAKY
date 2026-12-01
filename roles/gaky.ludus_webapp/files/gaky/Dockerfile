FROM python:3.12-slim
# ping tool present so the command-injection endpoint behaves realistically
RUN apt-get update && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5000
# debug=True (Werkzeug console) is intentional for this target
CMD ["python", "app.py"]
