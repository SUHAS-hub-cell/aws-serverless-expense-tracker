import json
import os
import sys

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import app  # noqa: E402


@pytest.fixture(autouse=True)
def dynamodb():
    os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_ACCESS_KEY_ID="x",
                      AWS_SECRET_ACCESS_KEY="x", TABLE_NAME="expenses")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="expenses", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "userId", "AttributeType": "S"},
                                  {"AttributeName": "sk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "userId", "KeyType": "HASH"},
                       {"AttributeName": "sk", "KeyType": "RANGE"}])
        app._table = None
        yield


def call(route, user="user-1", body=None, path_id=None):
    event = {"routeKey": route,
             "requestContext": {"authorizer": {"jwt": {"claims": {"sub": user}}}}}
    if body is not None:
        event["body"] = json.dumps(body)
    if path_id:
        event["pathParameters"] = {"id": path_id}
    res = app.handler(event)
    return res["statusCode"], json.loads(res["body"])


def expense(**over):
    base = {"title": "Lunch", "amount": 120.5, "type": "expense", "category": "Food", "date": "2026-12-01"}
    return {**base, **over}


def test_create_and_list_newest_first():
    call("POST /expenses", body=expense(date="2026-11-01", title="Old"))
    status, created = call("POST /expenses", body=expense(date="2026-12-05", title="New"))
    assert status == 201 and created["amount"] == 120.5 and "userId" not in created
    status, items = call("GET /expenses")
    assert status == 200 and [i["title"] for i in items] == ["New", "Old"]


@pytest.mark.parametrize("bad", [
    {"title": ""}, {"title": "x" * 41}, {"amount": -5}, {"amount": 0}, {"amount": "abc"},
    {"type": "gift"}, {"category": "Yachts"}, {"date": "01-12-2026"},
])
def test_validation_rejects_bad_input(bad):
    status, body = call("POST /expenses", body=expense(**bad))
    assert status == 400 and "message" in body


def test_users_are_isolated():
    call("POST /expenses", user="alice", body=expense())
    _, bobs = call("GET /expenses", user="bob")
    assert bobs == []
    _, alices = call("GET /expenses", user="alice")
    status, _ = call("DELETE /expenses/{id}", user="bob", path_id=alices[0]["id"])
    assert status == 404                       # bob cannot delete alice's item
    assert len(call("GET /expenses", user="alice")[1]) == 1


def test_delete_and_not_found():
    _, created = call("POST /expenses", body=expense())
    assert call("DELETE /expenses/{id}", path_id=created["id"])[0] == 204
    assert call("DELETE /expenses/{id}", path_id=created["id"])[0] == 404


def test_summary_totals():
    call("POST /expenses", body=expense(amount=1000, type="income", category="Salary"))
    call("POST /expenses", body=expense(amount=200.25, category="Food"))
    call("POST /expenses", body=expense(amount=99.75, category="Bills"))
    _, s = call("GET /summary")
    assert s["income"] == 1000 and s["expense"] == 300 and s["balance"] == 700
    assert s["byCategory"] == {"Food": 200.25, "Bills": 99.75}


def test_missing_auth_and_unknown_route():
    res = app.handler({"routeKey": "GET /expenses", "requestContext": {}})
    assert res["statusCode"] == 401
    assert call("GET /nope")[0] == 404


def test_invalid_json_body():
    res = app.handler({"routeKey": "POST /expenses", "body": "{oops",
                       "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "u"}}}}})
    assert res["statusCode"] == 400
