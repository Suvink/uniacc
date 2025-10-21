from flask import Flask, request, jsonify
from sklearn.ensemble import IsolationForest
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler
import pandas as pd
import numpy as np
import joblib
import os
import firebase_admin
from firebase_admin import credentials, firestore

app = Flask(__name__)

# Initialize Firebase
cred = credentials.Certificate('./firebase-key.json')
firebase_admin.initialize_app(cred)
db = firestore.client()

@app.route('/train', methods=['POST'])
def train():
    # Get data from Firestore
    docs = db.collection('taxpayers').stream()
    data = []
    for doc in docs:
        d = doc.to_dict()
        data.append([
            float(d.get('declared_income', 0)),
            float(d.get('declared_expense', 0)),
            float(d.get('transaction_volume', 0)),
            float(d.get('transaction_value', 0))
        ])
    df = pd.DataFrame(data, columns=['declared_income', 'declared_expense', 'transaction_volume', 'transaction_value'])
    
    scaler = StandardScaler()
    scaled_data = scaler.fit_transform(df)
    
    # Train IsolationForest
    iso = IsolationForest(contamination=0.1, random_state=42)
    iso.fit(scaled_data)
    
    # Train DBSCAN
    dbscan = DBSCAN(eps=0.5, min_samples=5)
    dbscan.fit(scaled_data)
    
    # Save models
    joblib.dump(scaler, 'models/scaler.pkl')
    joblib.dump(iso, 'models/iso.pkl')
    joblib.dump(dbscan, 'models/dbscan.pkl')
    
    # Save metadata
    metadata = {
        'trained': True,
        'n_taxpayers': len(df),
        'timestamp': pd.Timestamp.now().isoformat()
    }
    db.collection('models').document('metadata').set(metadata)
    
    return jsonify({'message': 'Models trained'})

@app.route('/detect', methods=['POST'])
def detect():
    data = request.json
    # Assume data is dict of taxpayer data
    scaler = joblib.load('models/scaler.pkl')
    iso = joblib.load('models/iso.pkl')
    
    # Scale the data
    df_data = pd.DataFrame([[
        float(data.get('declared_income', 0)),
        float(data.get('declared_expense', 0)),
        float(data.get('transaction_volume', 0)),
        float(data.get('transaction_value', 0))
    ]], columns=['declared_income', 'declared_expense', 'transaction_volume', 'transaction_value'])
    
    scaled = scaler.transform(df_data)
    scores = iso.decision_function(scaled)
    outliers = iso.predict(scaled)
    
    risk_score = (1 + scores[0]) / 2 if scores[0] > -1 else 0  # Scale to 0-1, anomaly = 0, normal = 1
    
    if outliers[0] == -1:
        reason = 'Anomaly detected by IsolationForest'
    else:
        reason = 'Normal'
    
    anomaly = {
        'taxpayer_id': data.get('taxpayer_id'),
        'risk_score': risk_score,
        'anomaly_reason': reason,
        'timestamp': pd.Timestamp.now().isoformat()
    }
    db.collection('anomalies').add(anomaly)
    
    return jsonify(anomaly)

if __name__ == '__main__':
    os.makedirs('models', exist_ok=True)
    app.run(port=5000, debug=True)
