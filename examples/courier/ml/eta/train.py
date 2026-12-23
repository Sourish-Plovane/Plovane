"""Train the ETA model on past deliveries (GPU if there is one) and report progress to the whiteboard."""

import json
import os
import sys

import torch
from torch import nn

from features import FEATURES, featurize

EPOCHS = int(os.environ.get("EPOCHS", 30))


class EtaNet(nn.Module):
    def __init__(self, width: int = 64):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(len(FEATURES), width), nn.ReLU(), nn.Linear(width, width), nn.ReLU(),
                                 nn.Linear(width, 1))

    def forward(self, x):
        return self.net(x).squeeze(-1)


def report(widget: str, **values) -> None:
    """Tell the whiteboard how training is going: Plovane reads these lines (set WIDGET ...)."""
    print("PLOVANE " + json.dumps({"widget": widget, **values}), flush=True)


def main(path: str = "data/deliveries.jsonl") -> None:
    rows = [json.loads(line) for line in open(path)]
    x = torch.tensor([featurize(r) for r in rows])
    y = torch.tensor([r["minutes"] for r in rows], dtype=torch.float32)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, x, y = EtaNet().to(device), x.to(device), y.to(device)
    optim = torch.optim.AdamW(model.parameters(), lr=3e-3)
    for epoch in range(1, EPOCHS + 1):
        optim.zero_grad()
        loss = nn.functional.l1_loss(model(x), y)
        loss.backward()
        optim.step()
        report("eta-train", value=epoch, max=EPOCHS, text=f"epoch {epoch}")
        report("eta-error", point=round(loss.item(), 2))
    torch.save(model.state_dict(), "eta.pt")
    report("eta-train", state="done", text=f"mean error {loss.item():.1f} min")


if __name__ == "__main__":
    main(*sys.argv[1:])
