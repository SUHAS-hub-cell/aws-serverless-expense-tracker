"""Lambda handler for the expense API (API Gateway HTTP API, payload format 2.0)."""
import json
import logging
import os
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

CATEGORIES = {"Food", "Transport", "Shopping", "Bills", "Health", "Salary", "Other"}
TYPES = {"income", "expense"}
MAX_ITEMS = 1000

_table = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _json(value):
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Not serializable: {type(value)}")


def respond(status, body=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body if body is not None else {}, default=_json),
    }


def user_id(event):
    """The Cognito user id (sub) comes from the verified JWT, never from the request body."""
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
    except KeyError:
        raise ApiError(401, "Unauthorized")


def parse_expense(raw):
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        raise ApiError(400, "Body must be valid JSON")

    title = str(data.get("title", "")).strip()
    if not 1 <= len(title) <= 40:
        raise ApiError(400, "Title must be 1-40 characters")
    try:
        amount = Decimal(str(data.get("amount"))).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ApiError(400, "Amount must be a number")
    if not Decimal("0") < amount <= Decimal("1000000000"):
        raise ApiError(400, "Amount must be greater than 0")
    kind = data.get("type")
    if kind not in TYPES:
        raise ApiError(400, "Type must be income or expense")
    category = data.get("category")
    if category not in CATEGORIES:
        raise ApiError(400, "Unknown category")
    try:
        day = date.fromisoformat(str(data.get("date")))
    except ValueError:
        raise ApiError(400, "Date must be YYYY-MM-DD")
    return {"title": title, "amount": amount, "type": kind, "category": category, "date": day.isoformat()}


def fetch_all(uid):
    items, kwargs = [], {
        "KeyConditionExpression": Key("userId").eq(uid),
        "ScanIndexForward": False,          # newest first (sort key starts with the date)
    }
    while len(items) < MAX_ITEMS:
        page = table().query(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return items[:MAX_ITEMS]


def public(item):
    out = {k: v for k, v in item.items() if k != "userId"}
    out["id"] = out.pop("sk")
    return out


def list_expenses(event):
    return respond(200, [public(i) for i in fetch_all(user_id(event))])


def create_expense(event):
    uid = user_id(event)
    data = parse_expense(event.get("body"))
    item = {"userId": uid, "sk": f"{data['date']}_{uuid.uuid4().hex}", **data}
    table().put_item(Item=item)
    return respond(201, public(item))


def delete_expense(event):
    uid = user_id(event)
    expense_id = (event.get("pathParameters") or {}).get("id", "")
    try:
        table().delete_item(
            Key={"userId": uid, "sk": expense_id},
            ConditionExpression="attribute_exists(sk)",
        )
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(404, "Expense not found")
        raise
    return respond(204)


def summary(event):
    income = expense = Decimal("0")
    by_category = {}
    for item in fetch_all(user_id(event)):
        if item["type"] == "income":
            income += item["amount"]
        else:
            expense += item["amount"]
            by_category[item["category"]] = by_category.get(item["category"], Decimal("0")) + item["amount"]
    return respond(200, {
        "income": income, "expense": expense, "balance": income - expense, "byCategory": by_category,
    })


ROUTES = {
    "GET /expenses": list_expenses,
    "POST /expenses": create_expense,
    "DELETE /expenses/{id}": delete_expense,
    "GET /summary": summary,
}


def handler(event, context=None):
    route = event.get("routeKey")
    try:
        fn = ROUTES.get(route)
        if fn is None:
            raise ApiError(404, "Route not found")
        return fn(event)
    except ApiError as err:
        return respond(err.status, {"message": err.message})
    except Exception:                      # never leak internals to the client
        logger.exception("Unhandled error on %s", route)
        return respond(500, {"message": "Internal server error"})
