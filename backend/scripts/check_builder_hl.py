"""Print raw HL API response for builder. Usage: python scripts/check_builder_hl.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
import httpx

def main():
    url = settings.HL_API_URL
    builder = (settings.HL_BUILDER_ADDRESS or "").strip()
    if not builder:
        print("HL_BUILDER_ADDRESS not set")
        sys.exit(1)
    print("HL_API_URL:", url)
    print("Builder:", builder)
    print()
    # maxBuilderFee
    resp = httpx.post(
        url,
        json={"type": "maxBuilderFee", "user": builder, "builder": builder},
        timeout=10.0,
    )
    print("maxBuilderFee (builder as user):")
    print("  status:", resp.status_code)
    print("  body:", resp.text[:500])
    print()
    # clearinghouseState - balance/margin HL sees
    resp2 = httpx.post(
        url,
        json={"type": "clearinghouseState", "user": builder},
        timeout=10.0,
    )
    print("clearinghouseState (builder account):")
    print("  status:", resp2.status_code)
    if resp2.status_code == 200:
        try:
            d = resp2.json()
            if isinstance(d, dict):
                print("  marginSummary:", d.get("marginSummary"))
                print("  withdrawable:", d.get("withdrawable"))
                for k, v in list(d.items())[:10]:
                    print(f"  {k}: {v}")
            else:
                print("  body:", str(d)[:300])
        except Exception:
            print("  body (raw):", resp2.text[:300])
    else:
        print("  body:", resp2.text[:300])

if __name__ == "__main__":
    main()
