import os
import time
from dotenv import load_dotenv
from pydantic import BaseModel
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient


class TriageCheck(BaseModel):
    tier: str
    model: str
    status: str
    latency_ms: int
    summary: str


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    fast_model = os.environ.get("FOUNDRY_FAST_MODEL", "gpt-4.1-mini")
    flagship_model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")

    print("Meridian OpsGrid AI :: Keyless Foundry v2 Verification")
    print(f"Endpoint: {endpoint}\n")

    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        checks = [
            ("Fast Triage", fast_model, "In one concise sentence under 20 words, classify an HTTP 503 spike on an East US 2 API gateway."),
            ("Flagship Synthesis", flagship_model, "In one concise sentence under 20 words, explain why multi-agent systems split triage and synthesis across model tiers."),
        ]
        for tier, model, prompt in checks:
            t0 = time.perf_counter()
            response = openai_client.responses.create(model=model, input=prompt)
            latency_ms = round((time.perf_counter() - t0) * 1000)
            result = TriageCheck(
                tier=tier,
                model=model,
                status="OK",
                latency_ms=latency_ms,
                summary=response.output_text.strip(),
            )
            print(f"[{result.status}] {result.tier} ({result.model}) - {result.latency_ms} ms")
            print(f"     {result.summary}\n")

    print("ALL FOUNDRY KEYLESS CHECKS PASSED (DefaultAzureCredential + Responses API v2)")


if __name__ == "__main__":
    main()
