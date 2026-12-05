import pytest
import hmac
import hashlib
import json
from decimal import Decimal
from handler import execute_action, handle_webhook

@pytest.fixture
def tenant_ctx():
    return {
        "access_token": "test_token_123",
        "webhook_secret": "super_secret_key"
    }

def test_calculate_buybox_price_floor_invariants():
    payload = {
        "product_sku": "ML-99283-X",
        "target_margin_percentage": 18.5,
        "shipping_cost_fixed": 12.4,
        "currency_code": "BRL"
    }
    ctx = {"access_token": "valid"}
    result = execute_action("calculate_buybox_price_floor", payload, ctx)
    
    assert result["action"] == "calculate_buybox_price_floor"
    assert result["currency"] == "BRL"
    # Calculation: (80 + 12.4) / (1 - 0.185 - 0.16) = 92.4 / 0.655 = 141.068...
    assert result["recommended_floor"] == 141.07
    assert "timestamp" in result

def test_secondary_actions_and_edge_cases():
    # Test monitor_competitor_price_velocity
    res1 = execute_action("monitor_competitor_price_velocity", {}, {})
    assert res1["avg_velocity"] == 120.26666666666667
    assert res1["status"] == "STABLE"

    # Test generate_margin_impact_report
    payload = {"sku": "TEST-001"}
    res2 = execute_action("generate_margin_impact_report", payload, {"access_token": "abc"})
    assert res2["sync_status"]["synced"] is True
    assert res2["breakdown"]["gross_price"] == 150.0
    assert res2["breakdown"]["marketplace_fee"] == 24.0
    assert res2["breakdown"]["net_profit"] == 33.6
    assert res2["breakdown"]["margin_pct"] == 22.4

def test_handle_webhook_security_and_logic(tenant_ctx):
    payload = {"order_id": "12345", "status": "paid"}
    msg = json.dumps(payload, sort_keys=True).encode()
    signature = hmac.new(tenant_ctx["webhook_secret"].encode(), msg, hashlib.sha256).hexdigest()
    
    webhook_payload = payload.copy()
    webhook_payload["x-apify-signature"] = signature
    
    result = handle_webhook("order.created", webhook_payload, tenant_ctx)
    assert result["handled"] is True
    assert result["action_taken"] == "recalculate_buybox"
    
    # Test invalid signature
    bad_payload = payload.copy()
    bad_payload["x-apify-signature"] = "wrong_sig"
    result_bad = handle_webhook("order.created", bad_payload, tenant_ctx)
    assert result_bad["handled"] is False
    assert result_bad["error"] == "Invalid signature"

def test_boundary_and_invalid_inputs():
    # Test unsupported action
    res = execute_action("unknown_action", {}, {})
    assert res["status"] == "unsupported_action"
    
    # Test invalid payload type
    with pytest.raises(ValueError, match="Invalid payload format"):
        execute_action("calculate_buybox_price_floor", "not_a_dict", {})
        
    # Test zero/boundary values for margin calculation
    payload = {"target_margin_percentage": 0, "shipping_cost_fixed": 0}
    res = execute_action("calculate_buybox_price_floor", payload, {})
    # (80 + 0) / (1 - 0 - 0.16) = 80 / 0.84 = 95.238...
    assert res["recommended_floor"] == 95.24
    
    # Test webhook event type not in list
    res_webhook = handle_webhook("unknown.event", {}, {})
    assert res_webhook["handled"] is False
    assert res_webhook["event_type"] == "unknown.event"