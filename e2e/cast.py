"""The people in the stories, and the run's port. Nothing here imports the site: conftest.py reads these
before it sets the site's environment, so the site is built with the run's settings, not a developer's."""
from __future__ import annotations

import socket
from dataclasses import dataclass


@dataclass(frozen=True)
class Person:
    name: str
    email: str
    phone: str

    @property
    def first(self) -> str:
        return self.name.split()[0]


# The people in the stories. Every address is on the site's email allowlist for the run.
JORDAN = Person("Jordan Ellis", "jordan@e2e.test", "+1 201 555 0147")
SAM = Person("Sam Rivera", "sam@e2e.test", "+1 973 555 0182")
PRIYA = Person("Priya Shah", "priya@e2e.test", "+1 917 555 0123")
JORDAN_WORK = Person("Jordan Ellis", "jordan.ellis@work.e2e.test", "+1 201 555 0147")   # Jordan's work email
JORDAN_NEW = Person("Jordan Ellis", "jordan.e@e2e.test", "+1 201 555 0147")             # the address Jordan moves to
HOME = "12 Prospect Ave, Hackensack, NJ"          # where Jordan is collected, as typed in the address box
OWNER_EMAIL = "owner@e2e.test"
ADMIN_PASSWORD = "owner's e2e password"
PEOPLE = (JORDAN, SAM, PRIYA)                      # the riders the explorers choose from
EVERYONE = PEOPLE + (JORDAN_WORK, JORDAN_NEW)      # every address a story sends to


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
