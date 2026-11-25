"""The activity log's table in DynamoDB (D-0018).

One item per entry, never changed once written:
- `pk` is the clinic and its date ("1#2026-11-26"), so a day's log is one query.
- `sk` is the moment in UTC and the entry's ID, so entries sort by time.
- `visit_key` and `patient_key` ("1#123") feed two indexes: a visit's history,
  and everything about one patient. An entry about neither isn't in them.
- `entry` is the whole entry as JSON. Nothing in it is queried.
- `keep_until` is when DynamoDB deletes the item by itself (its time to live).

The backend only adds items and queries them. In production its AWS role is
allowed nothing else, so it can't change or delete an entry (roadmap).
"""

import json
from datetime import UTC, datetime, timedelta

from django.conf import settings

from config import aws

VISIT_INDEX = "visit"
PATIENT_INDEX = "patient"


def _client():
    return aws.client("dynamodb")


def create_table(name: str) -> bool:
    """Make the table and switch on its time to live. False if it was there already."""
    client = _client()
    if name in client.list_tables()["TableNames"]:
        return False
    keys = ("pk", "sk", "visit_key", "patient_key")

    def index(name: str, key: str) -> dict:
        return {
            "IndexName": name,
            "KeySchema": [
                {"AttributeName": key, "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
        }

    client.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"} for key in keys],
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            index(VISIT_INDEX, "visit_key"),
            index(PATIENT_INDEX, "patient_key"),
        ],
    )
    client.update_time_to_live(
        TableName=name,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "keep_until"},
    )
    return True


def _key(clinic_id: int, thing_id: int) -> str:
    return f"{clinic_id}#{thing_id}"


def _item(entry: dict) -> dict:
    at = datetime.fromisoformat(entry["at"])
    keep_until = at + timedelta(days=settings.ACTIVITY_KEEP_DAYS)
    item = {
        "pk": {"S": f"{entry['clinic']}#{entry['day']}"},
        "sk": {"S": f"{entry['at']}#{entry['id']}"},
        "by": {"N": str(entry["by"])},
        "entry": {"S": json.dumps(entry, separators=(",", ":"), ensure_ascii=False)},
        "keep_until": {"N": str(int(keep_until.timestamp()))},
    }
    if entry.get("visit"):
        item["visit_key"] = {"S": _key(entry["clinic"], entry["visit"])}
    if entry.get("patient"):
        item["patient_key"] = {"S": _key(entry["clinic"], entry["patient"])}
    return item


def put(entry: dict) -> None:
    """Add an entry. One already there (sent twice) is left as it is.

    Raises aws.AwsError when the log can't be reached.
    """
    client = _client()
    try:
        client.put_item(
            TableName=settings.ACTIVITY_TABLE,
            Item=_item(entry),
            # Never over an existing item: an entry, once written, stays as it was.
            ConditionExpression="attribute_not_exists(pk)",
        )
    except client.exceptions.ConditionalCheckFailedException:
        pass


def _query(limit: int, **query) -> list[dict]:
    """Every entry the query finds, newest first, up to `limit`."""
    found: list[dict] = []
    query = {"TableName": settings.ACTIVITY_TABLE, "ScanIndexForward": False, **query}
    while len(found) < limit:
        page = _client().query(**query, Limit=min(limit - len(found), 500))
        found += [json.loads(item["entry"]["S"]) for item in page["Items"]]
        if "LastEvaluatedKey" not in page:
            break
        query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return found


def for_visit(clinic_id: int, visit_id: int, limit: int) -> list[dict]:
    return _query(
        limit,
        IndexName=VISIT_INDEX,
        KeyConditionExpression="visit_key = :key",
        ExpressionAttributeValues={":key": {"S": _key(clinic_id, visit_id)}},
    )


def for_patient(clinic_id: int, patient_id: int, limit: int) -> list[dict]:
    return _query(
        limit,
        IndexName=PATIENT_INDEX,
        KeyConditionExpression="patient_key = :key",
        ExpressionAttributeValues={":key": {"S": _key(clinic_id, patient_id)}},
    )


def for_day(clinic_id: int, day, user_id: int | None, limit: int) -> list[dict]:
    query = {
        "KeyConditionExpression": "pk = :day",
        "ExpressionAttributeValues": {":day": {"S": f"{clinic_id}#{day.isoformat()}"}},
        # A day's own items can be read as they are now, not a moment ago.
        "ConsistentRead": True,
    }
    if user_id is not None:
        query["FilterExpression"] = "#by = :by"
        query["ExpressionAttributeNames"] = {"#by": "by"}
        query["ExpressionAttributeValues"][":by"] = {"N": str(user_id)}
    return _query(limit, **query)


def utc_text(moment: datetime) -> str:
    """A moment as the log writes it: UTC, to the microsecond, so text order is time order."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
