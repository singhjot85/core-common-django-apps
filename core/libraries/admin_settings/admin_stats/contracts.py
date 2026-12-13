"""
Define inputs, validated count data, and rendered stat output.
"""

from dataclasses import dataclass
from enum import StrEnum

from django.contrib.admin import AdminSite
from django.http import HttpRequest
from rest_framework import serializers


class StatOutputType(StrEnum):
    """
    Identify the supported dashboard stat display.
    """

    COUNT = "count"


class CountStatSerializer(serializers.Serializer):
    """
    Validate the nonnegative aggregate displayed by a COUNT card.
    """

    count = serializers.IntegerField(min_value=0)


@dataclass(frozen=True)
class AdminStatsInput:
    """
    Carry the current request and admin site to a stat provider.
    """

    request: HttpRequest
    site: AdminSite


@dataclass(frozen=True)
class AdminStatsOutput:
    """
    Carry a cached or newly computed stat into the dashboard template.
    """

    key: str
    label: str
    output_type: StatOutputType
    admin_order: int
    data: dict[str, int]
    computed_at: str
