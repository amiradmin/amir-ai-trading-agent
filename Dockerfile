FROM python:3.12-slim
WORKDIR /agent
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mt5_history.py app.py engine.py feeds.py index.html ./
CMD ["python","-m","uvicorn","app:app","--host","127.0.0.1","--port","5186"]
