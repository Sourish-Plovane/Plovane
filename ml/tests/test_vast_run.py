"""The money and secret guards in ml/training/vast_run.py.

These are the parts that cost something when wrong: renting above the price
cap, or a GitHub token landing in text that vast.ai stores and displays. No
network is touched; the functions under test are pure.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def vast():
    name = "vast_run"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parent.parent / "training" / "vast_run.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def offer(price: float, offer_id: int = 1) -> dict:
    return {"id": offer_id, "dph_total": price, "gpu_name": "RTX A4000"}


class TestChooseOffer:
    def test_takes_the_cheapest(self, vast):
        chosen = vast.choose_offer([offer(0.15, 1), offer(0.09, 2), offer(0.12, 3)], max_price=0.2)
        assert chosen["id"] == 2

    def test_never_exceeds_the_cap(self, vast):
        chosen = vast.choose_offer([offer(0.25, 1), offer(0.18, 2)], max_price=0.2)
        assert chosen["dph_total"] <= 0.2

    def test_refuses_rather_than_overspend(self, vast):
        with pytest.raises(RuntimeError, match=r"no offer at or under \$0\.100/hr.*\$0\.150"):
            vast.choose_offer([offer(0.15), offer(0.30)], max_price=0.10)

    def test_refuses_an_empty_market(self, vast):
        with pytest.raises(RuntimeError, match="no offer"):
            vast.choose_offer([], max_price=1.0)


class TestOnstart:
    def test_carries_no_token(self, vast, monkeypatch):
        # vast.ai stores and shows the onstart text, so the token may only
        # appear as a reference that the box expands at run time.
        monkeypatch.setenv("GH_RESULTS_TOKEN", "github_pat_SECRET123")
        script = vast.build_onstart("run1", max_hours=2)
        assert "github_pat_SECRET123" not in script
        assert "${GH_TOKEN}" in script

    def test_never_traces_commands(self, vast):
        # `set -x` would echo $REPO into the log with the token expanded.
        script = vast.build_onstart("run1", max_hours=2)
        assert not any(line.strip().startswith("set -x") for line in script.splitlines())

    def test_bounds_the_job_by_the_time_cap(self, vast):
        assert "timeout 7200 " in vast.build_onstart("run1", max_hours=2)

    def test_reports_back_even_when_the_job_fails(self, vast):
        # No `set -e`, and the push comes after the job whatever its exit
        # status: a crash log is the result most worth having back.
        script = vast.build_onstart("run1", max_hours=2)
        assert "set -e" not in script
        job = script.index("ml/training/gpu_box_setup.sh")
        assert script.index("git push", job) > job
        assert "exit_status" in script

    def test_pushes_to_its_own_results_branch_only(self, vast):
        script = vast.build_onstart("20261016T000000Z", max_hours=1)
        assert "HEAD:refs/heads/gpu-results/20261016T000000Z" in script
        assert "HEAD:refs/heads/Sourish" not in script


    def test_copies_logs_to_a_progress_branch_while_running(self, vast):
        # A box that dies mid-run must still leave its logs somewhere.
        script = vast.build_onstart("20261126T000000Z", max_hours=1)
        assert "HEAD:refs/heads/gpu-progress/20261126T000000Z" in script
        assert script.index("progress &") < script.index("timeout 3600 ")

    def test_retries_the_results_push(self, vast):
        assert "for attempt in 1 2 3" in vast.build_onstart("run1", max_hours=1)


class TestOfferFilter:
    def test_excludes_gpus_this_image_cannot_drive(self, vast):
        # Pascal/Volta are dropped by current PyTorch; Blackwell needs a newer
        # CUDA build than the image pins.
        cap = vast.OFFER_FILTER["compute_cap"]
        assert cap["gte"] >= 800 and cap["lt"] <= 1000
        assert "cuda12.4" in vast.IMAGE

    def test_skips_hosts_that_cannot_reach_github(self, vast):
        offers = [{"dph_total": 0.10, "geolocation": "China, CN"},
                  {"dph_total": 0.20, "geolocation": "Poland, PL"}]
        assert vast.choose_offer(offers, max_price=0.45)["geolocation"] == "Poland, PL"

    def test_asks_for_one_gpu(self, vast):
        assert vast.OFFER_FILTER["num_gpus"] == {"eq": 1}


class TestSecret:
    def test_matches_the_name_whatever_its_capitalisation(self, vast, monkeypatch):
        monkeypatch.delenv("VAST_API_KEY", raising=False)
        monkeypatch.setenv("Vast_Api_Key", "k1")
        assert vast.secret("VAST_API_KEY") == "k1"

    def test_an_exact_match_wins(self, vast, monkeypatch):
        monkeypatch.setenv("VAST_API_KEY", "exact")
        monkeypatch.setenv("vast_api_key", "other")
        assert vast.secret("VAST_API_KEY") == "exact"

    def test_absent_or_empty_is_none(self, vast, monkeypatch):
        for name in [k for k in os.environ if k.lower() == "gh_results_token"]:
            monkeypatch.delenv(name)
        assert vast.secret("GH_RESULTS_TOKEN") is None
        monkeypatch.setenv("GH_RESULTS_TOKEN", "")
        assert vast.secret("GH_RESULTS_TOKEN") is None


class TestDestroy:
    def _api_raising(self, vast, status):
        def api(*_args, **_kwargs):
            raise vast.ApiError(status, f"DELETE /instances/1/ -> {status}")
        return api

    def test_reports_success(self, vast, monkeypatch):
        monkeypatch.setattr(vast, "api", lambda *a, **k: {"success": True})
        assert vast.destroy(1, "k") == "destroyed instance 1"

    def test_a_404_means_already_gone_not_billing(self, vast, monkeypatch):
        monkeypatch.setattr(vast, "api", self._api_raising(vast, 404))
        message = vast.destroy(1, "k")
        assert "already gone" in message and "billing" not in message

    def test_any_other_error_warns_it_is_still_billing(self, vast, monkeypatch):
        monkeypatch.setattr(vast, "api", self._api_raising(vast, 500))
        message = vast.destroy(1, "k")
        assert "could not destroy" in message and "still billing" in message


class TestFinalWeights:
    def test_uploads_the_final_model_as_a_release_asset(self, vast):
        script = vast.build_onstart("20261017T000000Z", max_hours=1)
        assert "cross-encoder-20261017T000000Z" in script
        assert "assets?name=cross_encoder_final.pt" in script
        # Before the results push, so the upload's answer is pushed with it.
        assert script.index("release_asset.json") < script.index("HEAD:refs/heads/gpu-results/")

    def test_the_upload_never_runs_curl_verbose(self, vast):
        script = vast.build_onstart("run1", max_hours=1)
        commands = [l for l in script.splitlines() if not l.lstrip().startswith("#")]
        assert not any(" -v " in l or l.rstrip().endswith(" -v") or "--verbose" in l for l in commands)


# Input: none
# Output: None
# Processing: The serving box fetches and decrypts the adapter, serves it under the whiteboard's model name behind the key, and destroys itself when idle or when the server stops.
# Changed by: Claude Code
# Date: 2026-11-28
def test_serving_box_stops_itself_when_idle(vast):
    script = vast.build_serve_onstart("https://example.com/a.tar.gz", idle_minutes=30, max_hours=4)
    assert 'curl -sSL -o adapter.tar.gz.enc "https://example.com/a.tar.gz"' in script
    assert "openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -pass env:WB_KEY" in script
    assert "--lora-modules plovane-whiteboard=/root/adapter" in script and '--api-key "$VLLM_KEY"' in script
    assert "timeout 14400 " in script and "-gt 1800 ]" in script and "kill -0 $SERVER" in script
    assert script.rstrip().endswith('"https://console.vast.ai/api/v0/instances/${CONTAINER_ID}/" || true')
    assert "VLLM_KEY=" not in script and "WB_KEY=" not in script  # keys travel in the environment, never in the script


# Input: vast (module)
# Output: None
# Processing: The trained adapter leaves the training box only encrypted with WB_KEY, under the encrypted asset name; the plain copy is removed and never uploaded.
# Changed by: Claude Code
# Date: 2026-11-28
def test_adapter_is_uploaded_encrypted_only(vast):
    script = vast.build_onstart("run1", max_hours=1, job="whiteboard")
    assert "-pass env:WB_KEY" in script and "WB_KEY=" not in script
    assert "--data-binary @/root/whiteboard_lora_adapter.tar.gz.enc" in script
    assert "assets?name=whiteboard_lora_adapter.tar.gz.enc" in script
    assert "@/root/whiteboard_lora_plain" not in script and "rm -f /root/whiteboard_lora_plain.tar.gz" in script


# Input: vast (module), tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: The key is made once, readable only by its owner, and the same key comes back every time.
# Changed by: Claude Code
# Date: 2026-11-28
def test_model_key_is_made_once_and_private(vast, tmp_path, monkeypatch):
    monkeypatch.setattr(vast, "KEY_FILE", tmp_path / "model_key")
    first = vast.model_key()
    assert len(first) >= 40 and vast.model_key() == first
    assert (tmp_path / "model_key").stat().st_mode & 0o777 == 0o600


# Input: vast (module), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: The whiteboard job asks only for hosts with a fast line (it downloads a big base model); other jobs keep the usual floor.
# Changed by: Claude Code
# Date: 2026-11-30
def test_whiteboard_job_asks_for_a_fast_line(vast, monkeypatch):
    asked = []
    monkeypatch.setattr(vast, "api", lambda method, path, **_: asked.append(path) or {"offers": []})
    vast.search_offers("whiteboard")
    vast.search_offers("cross-encoder")
    assert '"inet_down": {"gte": 800}' in vast.urllib.parse.unquote(asked[0])
    assert '"inet_down": {"gte": 200}' in vast.urllib.parse.unquote(asked[1])


# Input: vast (module), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: Destroying survives this machine being briefly offline: network errors are retried, and the instance is destroyed once the line is back.
# Changed by: Claude Code
# Date: 2026-11-30
def test_destroy_retries_while_offline(vast, monkeypatch):
    calls = []

    # Input: method (str), path (str), **_ (Any)
    # Output: dict
    # Processing: Fails twice as if offline, then succeeds.
    # Changed by: Claude Code
    # Date: 2026-11-30
    def flaky(method, path, **_):
        calls.append(path)
        if len(calls) < 3:
            raise vast.urllib.error.URLError("nodename nor servname provided")
        return {}

    monkeypatch.setattr(vast, "api", flaky)
    monkeypatch.setattr(vast.time, "sleep", lambda s: None)
    assert vast.destroy(7, "k") == "destroyed instance 7" and len(calls) == 3


# Input: vast (module)
# Output: None
# Processing: The box gives up on a base-model download that has not finished in 40 minutes, so a slow host cannot eat the whole time cap.
# Changed by: Claude Code
# Date: 2026-11-30
def test_model_download_has_a_deadline():
    script = (Path(__file__).resolve().parent.parent / "training" / "whiteboard_box_setup.sh").read_text()
    assert "download_deadline=$(( $(date +%s) + 2400 ))" in script and 'timeout "$left"' in script
    assert "exit 3" in script and "HF_HUB_ENABLE_HF_TRANSFER=1" in script and "hf_transfer" in script


# Input: vast (module), monkeypatch (pytest.MonkeyPatch), capsys (pytest.CaptureFixture)
# Output: None
# Processing: --prefer-from sends the box the starting adapter's address and the preference mode; the key stays redacted in a dry run.
# Changed by: Claude Code
# Date: 2026-11-30
def test_prefer_from_starts_preference_training(vast, monkeypatch, capsys):
    import argparse

    monkeypatch.setattr(vast, "search_offers", lambda job, **_: [offer(0.5)])
    monkeypatch.setattr(vast, "adapter_release", lambda tag: (tag, f"https://example.test/{tag}.enc"))
    args = argparse.Namespace(job="whiteboard", gpu=None, gpu_ram=None, max_price=1.0, max_hours=3, model=None,
                              epochs=None, flags=None, score_release=None, prefer_from="whiteboard-lora-x",
                              dry_run=True, yes=False)
    assert vast.run(args) == 0
    shown = capsys.readouterr().out
    assert '"WB_MODE": "prefer"' in shown and "https://example.test/whiteboard-lora-x.enc" in shown
    assert '"WB_KEY": "<redacted>"' in shown
    script = (Path(__file__).resolve().parent.parent / "training" / "whiteboard_box_setup.sh").read_text()
    assert 'if [ "${WB_MODE:-}" = prefer ]' in script and "prefer_whiteboard.py" in script


# Input: vast (module), monkeypatch (pytest.MonkeyPatch), capsys (pytest.CaptureFixture)
# Output: None
# Processing: A rented box that sits "exited" is given up on after five checks and destroyed, instead of waiting out the time cap.
# Changed by: Claude Code
# Date: 2026-12-01
def test_stopped_box_is_given_up_on(vast, monkeypatch, capsys):
    import argparse

    calls = []

    # Input: method (str), path (str), **_ (Any)
    # Output: dict
    # Processing: vast.ai as seen by the runner: renting works, the instance then reports "exited".
    # Changed by: Claude Code
    # Date: 2026-12-01
    def fake_api(method, path, **_):
        calls.append(method)
        if method == "PUT":
            return {"success": True, "new_contract": 9}
        return {"instances": {"actual_status": "exited"}} if method == "GET" else {}

    monkeypatch.setattr(vast, "search_offers", lambda job, **_: [offer(0.5)])
    monkeypatch.setattr(vast, "api", fake_api)
    monkeypatch.setattr(vast, "secret", lambda name: "x")
    monkeypatch.setattr(vast, "model_key", lambda: "k")
    monkeypatch.setattr(vast, "branch_exists", lambda branch: False)
    monkeypatch.setattr(vast, "token_can_push", lambda token: None)
    monkeypatch.setattr(vast.time, "sleep", lambda s: None)
    args = argparse.Namespace(job="whiteboard", gpu=None, gpu_ram=None, max_price=1.0, max_hours=3, model=None,
                              epochs=None, flags=None, score_release=None, prefer_from=None, dry_run=False, yes=True,
                              poll_seconds=0)
    vast.run(args)
    out = capsys.readouterr().out
    assert "the instance stopped (exited)" in out and "destroyed instance 9" in out
    assert calls.count("GET") == 5 and calls[-1] == "DELETE"
