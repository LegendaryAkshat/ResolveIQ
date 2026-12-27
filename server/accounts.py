"""Provision individual workspace accounts outside the web server."""

import argparse
import json
import secrets
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal, get_args

from argon2 import PasswordHasher
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from .runtime import secret

Role = Literal["viewer", "agent", "manager"]
Username = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,47}$")]
DEFAULT_FILE = Path(__file__).resolve().parents[1] / "data" / "accounts.json"
hasher = PasswordHasher()


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    role: Role
    password_hash: str = Field(pattern=r"^\$argon2id\$")

    @property
    def stamp(self) -> str:
        return sha256(f"{self.role}:{self.password_hash}".encode()).hexdigest()


Accounts = dict[Username, Account]


def load_accounts() -> Accounts:
    raw = secret("RESOLVEIQ_USERS")
    if raw is None:
        raw = DEFAULT_FILE.read_text("utf8") if DEFAULT_FILE.exists() else "{}"
    try:
        accounts = TypeAdapter(Accounts).validate_json(raw)
        for account in accounts.values():
            hasher.check_needs_rehash(account.password_hash)
    except (ValidationError, ValueError):
        raise ValueError("Invalid ResolveIQ account configuration.") from None
    if not accounts:
        raise ValueError("Provision users with python -m server.accounts or set RESOLVEIQ_USERS.")
    return accounts


def provision(path: Path, username: str, role: Role, *, rotate: bool = False) -> str:
    username = TypeAdapter(Username).validate_python(username)
    accounts = json.loads(path.read_text("utf8")) if path.exists() else {}
    if username in accounts and not rotate:
        raise ValueError("Account already exists. Use --rotate to change its access.")
    password = secrets.token_urlsafe(18)
    accounts[username] = Account(role=role, password_hash=hasher.hash(password)).model_dump()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(accounts, indent=2) + "\n", "utf8")
    temporary.replace(path)
    return password


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("role", choices=get_args(Role))
    parser.add_argument("--rotate", action="store_true")
    args = parser.parse_args()
    password = provision(DEFAULT_FILE, args.username, args.role, rotate=args.rotate)
    print(f"Save this one-time display of {args.username}'s password: {password}")
    print("Restart the server to apply account changes.")
