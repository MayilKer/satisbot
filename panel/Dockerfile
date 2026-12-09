FROM python:3.12-slim

WORKDIR /panel
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["streamlit", "run", "operator_panel.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.runOnSave=true"]