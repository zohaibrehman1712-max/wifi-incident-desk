FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir gunicorn==23.0.0 && useradd -u 10001 -m desk
COPY app.py store.py agent.py manage.py ./
COPY index.html desk.css desk.js qr.js ./
RUN install -d -m 700 -o desk -g desk /app/data
USER desk
EXPOSE 8080
CMD ["gunicorn","--bind","0.0.0.0:8080","--workers","1","--threads","6","--timeout","45","app:application"]
