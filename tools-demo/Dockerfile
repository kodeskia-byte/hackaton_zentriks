FROM python:3.12-slim
WORKDIR /app
COPY tools-demo/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY tools-demo/app /app/app
ENV PYTHONPATH=/app
EXPOSE 8082
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8082"]
