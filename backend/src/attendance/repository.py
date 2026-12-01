"""DynamoDB access for the Attendance table. The only module that talks to DynamoDB."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

BY_DATE_INDEX = "byDate"

_tables: dict[str, Any] = {}


class AlreadyExistsError(Exception):
    """A record for this user and day already exists."""


class ConditionFailedError(Exception):
    """A conditional update did not match the current item."""


def _is_condition_failure(err: ClientError) -> bool:
    return err.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def get_table(name: str) -> Any:
    """Table handle created once per Lambda container."""
    if name not in _tables:
        _tables[name] = boto3.resource("dynamodb").Table(name)
    return _tables[name]


def reset_cache() -> None:
    _tables.clear()


class AttendanceRepository:
    def __init__(self, table: Any) -> None:
        self._table = table

    @classmethod
    def from_table_name(cls, name: str) -> AttendanceRepository:
        return cls(get_table(name))

    def get(self, user_id: str, work_date: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"userId": user_id, "workDate": work_date})
        return resp.get("Item")

    def put_sign_in(self, item: dict[str, Any]) -> None:
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(userId)",
            )
        except ClientError as err:
            if _is_condition_failure(err):
                raise AlreadyExistsError from err
            raise

    def update_sign_out(
        self, user_id: str, work_date: str, sign_out_at: str, worked_minutes: int
    ) -> dict[str, Any]:
        try:
            resp = self._table.update_item(
                Key={"userId": user_id, "workDate": work_date},
                UpdateExpression="SET signOutAt = :out, workedMinutes = :mins",
                ConditionExpression=(
                    "attribute_exists(signInAt) AND attribute_not_exists(signOutAt)"
                ),
                ExpressionAttributeValues={":out": sign_out_at, ":mins": worked_minutes},
                ReturnValues="ALL_NEW",
            )
        except ClientError as err:
            if _is_condition_failure(err):
                raise ConditionFailedError from err
            raise
        return resp["Attributes"]

    def _query_all(self, **kwargs: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while True:
            resp = self._table.query(**kwargs)
            items.extend(resp.get("Items", []))
            last = resp.get("LastEvaluatedKey")
            if not last:
                return items
            kwargs["ExclusiveStartKey"] = last

    def list_for_user(self, user_id: str, date_from: str, date_to: str) -> list[dict[str, Any]]:
        return self._query_all(
            KeyConditionExpression=Key("userId").eq(user_id)
            & Key("workDate").between(date_from, date_to),
        )

    def list_for_date(self, work_date: str) -> list[dict[str, Any]]:
        return self._query_all(
            IndexName=BY_DATE_INDEX,
            KeyConditionExpression=Key("workDate").eq(work_date),
        )
