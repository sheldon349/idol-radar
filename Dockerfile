FROM python:3.13-slim
WORKDIR /app
COPY radar radar
ENV RADAR_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8787
CMD ["python", "-m", "radar", "--host", "0.0.0.0"]
