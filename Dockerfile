FROM python:3.11-slim

# Install Java (for EPUBCheck) & Node.js (for DAISY Ace)
RUN apt-get update && apt-get install -y default-jre nodejs npm wget unzip && rm -rf /var/lib/apt/lists/*

# Install DAISY Ace globally
RUN npm install -g @daisy/ace

# Download & extract EPUBCheck 5.3.0
RUN wget -q https://github.com/w3c/epubcheck/releases/download/v5.3.0/epubcheck-5.3.0.zip \
    && unzip -q epubcheck-5.3.0.zip -d /opt/ \
    && rm epubcheck-5.3.0.zip

WORKDIR /app
COPY . /app

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8501

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]