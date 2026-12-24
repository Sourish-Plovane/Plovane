"""Serve ETA predictions: GET /predict?km=3.2&stops=2"""

import datetime as dt

import torch
from fastapi import FastAPI

from features import featurize
from train import EtaNet

app = FastAPI(title="eta")
model = EtaNet()
model.load_state_dict(torch.load("eta.pt", map_location="cpu", weights_only=True))
model.eval()


@app.get("/predict")
def predict(km: float, stops: int = 2, rain: bool = False):
    now = dt.datetime.now()
    x = torch.tensor(featurize({"km": km, "stops": stops, "hour": now.hour, "weekday": now.weekday(), "rain": rain}))
    with torch.no_grad():
        return {"minutes": max(5, round(float(model(x.unsqueeze(0))[0])))}
