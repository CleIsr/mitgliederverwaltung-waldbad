"""Benutzerrollen und ihre Rechte."""

from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    KASSIERER = "kassierer"
    VORSTAND = "vorstand"

    @property
    def label(self) -> str:
        return {
            Role.ADMIN: "Administrator",
            Role.KASSIERER: "Kassierer",
            Role.VORSTAND: "Vorstand",
        }[self]

    @property
    def sees_bank_data(self) -> bool:
        return self in (Role.ADMIN, Role.KASSIERER)

    @property
    def manages_contributions(self) -> bool:
        return self in (Role.ADMIN, Role.KASSIERER)

    @property
    def manages_master_data(self) -> bool:
        return self is Role.ADMIN

    @property
    def manages_users(self) -> bool:
        return self is Role.ADMIN

    @property
    def may_delete_persons(self) -> bool:
        return self in (Role.ADMIN, Role.KASSIERER)
