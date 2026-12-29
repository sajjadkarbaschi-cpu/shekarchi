"""Wait for the current Pages artifact using JSON, without shell/jq quoting."""
import json
import os
import subprocess
import time


def matching_id(data, name, expected_id=""):
    for artifact in data.get("artifacts", []):
        if (artifact.get("name") == name and artifact.get("expired") is False
                and artifact.get("size_in_bytes", 0) > 0
                and artifact.get("id")
                and (not expected_id or str(artifact["id"]) == expected_id)):
            return artifact["id"]
    return None


def wait(fetch, name, expected_id="", attempts=9, pause=time.sleep):
    for attempt in range(1, attempts+1):
        try:
            artifact_id = matching_id(fetch(), name, expected_id)
            if artifact_id:
                print(f"Artifact ready: {artifact_id}", flush=True)
                return artifact_id
            print(f"Artifact not visible yet ({attempt}/{attempts})", flush=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"Artifact API check {attempt}/{attempts}: {type(exc).__name__}", flush=True)
        if attempt < attempts:
            pause(10)
    raise RuntimeError("Pages artifact not visible after retries")


def main():
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}/artifacts?per_page=100"
    def fetch():
        completed = subprocess.run(["gh", "api", endpoint], capture_output=True,
                                   text=True, timeout=15, check=True)
        return json.loads(completed.stdout)
    wait(fetch, os.environ["ARTIFACT"], os.environ.get("EXPECTED_ID", ""))


if __name__ == "__main__":
    main()
