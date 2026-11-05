# Versione di Python, leggera
FROM python:3.13-slim

# Imposta la directory di lavoro
WORKDIR /app

# Installazione dipendenze di sistema necessarie per i driver di MySQL
RUN apt-get update && apt-get install -y \
    gcc \
    default-libmysqlclient-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Copia ed installa i requisiti di Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia resto del codice del backend
COPY . . 

# Espone la porta di Flask
EXPOSE 5000

# Comando di avvio applicazione
CMD ["python", "app.py"]