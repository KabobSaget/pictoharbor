FROM python:3.12-slim
WORKDIR /srv/pictoharbor
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN mkdir -p /srv/pictoharbor/data
ENV DATA_DIR=/srv/pictoharbor/data
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
